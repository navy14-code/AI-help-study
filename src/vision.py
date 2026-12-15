"""Phân tích khung hình webcam cho Trợ lý học tập thông minh.

Nhận diện:
- Nhắm mắt / buồn ngủ: ưu tiên điểm "chớp mắt" (blendshape eyeBlink) của
  MediaPipe Face Landmarker, kết hợp EAR tính theo pixel với ngưỡng tự hiệu
  chỉnh theo mắt từng người.
- Ngồi quá sát: độ rộng khuôn mặt so với khung hình.
- Rời khỏi bàn học: không thấy khuôn mặt trong một khoảng thời gian.

Nếu thiếu file mô hình assets/models/face_landmarker.task, module tự quay về
Face Mesh cũ (chỉ dùng EAR).
"""

from __future__ import annotations

import math
import sys
import threading
import time
from collections import deque
from pathlib import Path

import cv2
import mediapipe as mp
import numpy as np


def _resource_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


MODEL_PATH = _resource_dir() / "assets" / "models" / "face_landmarker.task"

# ---- Ngưỡng có thể chỉnh khi thử thực tế ----
FRAME_WIDTH = 640
FRAME_HEIGHT = 480

BLINK_THRESHOLD = 0.40      # điểm eyeBlink trung bình 2 mắt (0..1) coi là nhắm
EAR_FALLBACK_THRESHOLD = 0.21  # EAR theo pixel khi chưa hiệu chỉnh xong
EAR_MIN_THRESHOLD = 0.19       # ngưỡng sàn, tránh tụt quá thấp không bắt được nhắm mắt
EAR_CLOSED_FACTOR = 0.72       # nhắm khi EAR < 72% mức mắt mở bình thường của người đó
EAR_MIN_CALIBRATION = 30       # số khung hình cần để biết mức mắt mở
DROWSY_SECONDS = 2.0           # nhắm mắt hoặc cúi gục đầu liên tục bao lâu thì coi là buồn ngủ
REOPEN_GRACE_SECONDS = 0.4     # mở mắt thoáng qua dưới mức này vẫn tính là đang nhắm
HEAD_DOWN_RATIO = 1.75         # (trán->mũi) / (mũi->cằm) >= ngưỡng này coi là cúi gục đầu

CLOSE_FACE_RATIO = 0.32        # tỷ lệ kích thước khuôn mặt so với khung hình
CLOSE_HYSTERESIS = 0.03        # tránh nhấp nháy ở ranh giới ngồi sát
CLOSE_SECONDS = 3.5

AWAY_SECONDS = 10.0         # không thấy mặt bao lâu thì coi là rời bàn học

# 6 điểm quanh mỗi mắt theo thứ tự công thức EAR:
# góc ngoài, mí trên 1, mí trên 2, góc trong, mí dưới 2, mí dưới 1.
RIGHT_EYE = (33, 160, 158, 133, 153, 144)
LEFT_EYE = (362, 385, 387, 263, 373, 380)

FACE_OVAL = (
    10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288,
    397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136,
    172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
)


class StudyVisionAnalyzer:
    """Đọc từng khung hình và trả về trạng thái tập trung của học sinh."""

    def __init__(self, debug_overlay: bool = False) -> None:
        self.debug_overlay = debug_overlay
        self._lock = threading.Lock()
        self._landmarker = None   # Face Landmarker (Tasks API) nếu có mô hình
        self._mesh = None         # Face Mesh cũ để dự phòng
        self._mode: str | None = None
        self._last_ts_ms = 0

        self._closed_since: float | None = None
        self._open_since: float | None = None
        self._too_close_since: float | None = None
        self._was_too_close = False
        self._no_face_since: float | None = None
        self._blink_window: deque[float] = deque(maxlen=3)
        self._ear_window: deque[float] = deque(maxlen=3)
        # Lịch sử EAR khi mắt mở, để tự tìm "mức mắt mở" của từng người.
        self._ear_history: deque[float] = deque(maxlen=300)

    # ------------------------------------------------------------------ mô hình
    def _ensure_model(self) -> None:
        """Tạo mô hình ở luồng camera (MediaPipe không cho dùng chéo luồng)."""
        if self._mode is not None:
            return
        if MODEL_PATH.is_file():
            try:
                from mediapipe.tasks import python as mp_python
                from mediapipe.tasks.python import vision as mp_vision

                options = mp_vision.FaceLandmarkerOptions(
                    base_options=mp_python.BaseOptions(model_asset_buffer=MODEL_PATH.read_bytes()),
                    running_mode=mp_vision.RunningMode.VIDEO,
                    num_faces=1,
                    output_face_blendshapes=True,
                    min_face_detection_confidence=0.5,
                    min_face_presence_confidence=0.5,
                    min_tracking_confidence=0.5,
                )
                self._landmarker = mp_vision.FaceLandmarker.create_from_options(options)
                self._mode = "landmarker"
                return
            except Exception:
                self._landmarker = None
        self._mesh = mp.solutions.face_mesh.FaceMesh(
            static_image_mode=False,
            max_num_faces=1,
            refine_landmarks=True,
            min_detection_confidence=0.5,
            min_tracking_confidence=0.5,
        )
        self._mode = "mesh"

    def _detect(self, rgb: np.ndarray):
        """Trả về (landmarks, blink_score hoặc None)."""
        if self._mode == "landmarker":
            ts_ms = max(self._last_ts_ms + 1, int(time.monotonic() * 1000))
            self._last_ts_ms = ts_ms
            image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            result = self._landmarker.detect_for_video(image, ts_ms)
            if not result.face_landmarks:
                return None, None
            blink = None
            if result.face_blendshapes:
                scores = {c.category_name: c.score for c in result.face_blendshapes[0]}
                if "eyeBlinkLeft" in scores and "eyeBlinkRight" in scores:
                    blink = (scores["eyeBlinkLeft"] + scores["eyeBlinkRight"]) / 2.0
            return result.face_landmarks[0], blink

        result = self._mesh.process(rgb)
        if not result.multi_face_landmarks:
            return None, None
        return result.multi_face_landmarks[0].landmark, None

    # ------------------------------------------------------------- xử lý khung
    def process_frame(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, dict]:
        """Xử lý một khung hình BGR, trả về (ảnh đã vẽ, trạng thái)."""
        with self._lock:
            return self._process_locked(frame_bgr)

    def _process_locked(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, dict]:
        now = time.monotonic()
        if frame_bgr is None or frame_bgr.size == 0:
            blank = np.zeros((FRAME_HEIGHT, FRAME_WIDTH, 3), dtype=np.uint8)
            return blank, self._no_face_state(now)

        frame = cv2.resize(frame_bgr, (FRAME_WIDTH, FRAME_HEIGHT))
        frame = cv2.flip(frame, 1)  # lật gương cho tự nhiên
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

        self._ensure_model()
        landmarks, blink = self._detect(rgb)

        if landmarks is None:
            state = self._no_face_state(now)
            if self.debug_overlay:
                self._draw_hud(frame, state)
            return frame, state

        self._no_face_since = None
        height, width = frame.shape[:2]
        ear = self._smooth(self._ear_window, self._average_ear(landmarks, width, height))
        blink_value = self._smooth(self._blink_window, blink) if blink is not None else None
        face_ratio = self._face_width_ratio(landmarks)

        eyes_closed = self._eyes_closed(ear, blink_value)
        head_ratio = self._head_pitch_ratio(landmarks)
        head_down = head_ratio >= HEAD_DOWN_RATIO
        # Chỉ lấy mẫu mắt mở khi mắt thực sự mở rõ và đầu không cúi gục.
        if not eyes_closed and not head_down and (blink_value is None or blink_value < 0.25) and ear >= EAR_MIN_THRESHOLD:
            self._ear_history.append(ear)
        is_drowsy = self._update_drowsy(eyes_closed or head_down, now)
        is_too_close = self._update_too_close(face_ratio, now)

        state = {
            "face_detected": True,
            "is_away": False,
            "eyes_closed": eyes_closed,
            "head_down": head_down,
            "is_drowsy": is_drowsy,
            "is_too_close": is_too_close,
            "ear_value": round(ear, 3),
            "blink_score": round(blink_value, 3) if blink_value is not None else None,
            "head_ratio": round(head_ratio, 2),
            "face_ratio": round(face_ratio, 3),
        }
        self._draw_face(frame, landmarks, state)
        if self.debug_overlay:
            self._draw_hud(frame, state)
        return frame, state

    def close(self) -> None:
        """Giải phóng mô hình khi thoát ứng dụng."""
        with self._lock:
            if self._landmarker is not None:
                self._landmarker.close()
                self._landmarker = None
            if self._mesh is not None:
                self._mesh.close()
                self._mesh = None
            self._mode = None

    # ------------------------------------------------------------ tính toán
    @staticmethod
    def _smooth(window: deque, value: float) -> float:
        window.append(value)
        return sum(window) / len(window)

    def _average_ear(self, landmarks, width: int, height: int) -> float:
        return (
            self._eye_aspect_ratio(landmarks, RIGHT_EYE, width, height)
            + self._eye_aspect_ratio(landmarks, LEFT_EYE, width, height)
        ) / 2.0

    @staticmethod
    def _eye_aspect_ratio(landmarks, indices, width: int, height: int) -> float:
        """EAR (Soukupová & Čech) tính trên toạ độ pixel.

        Toạ độ MediaPipe chuẩn hoá x theo chiều rộng, y theo chiều cao; phải đổi
        ra pixel trước, nếu không EAR bị phóng to 640/480 lần và mắt nhắm không
        bao giờ tụt dưới ngưỡng.
        """
        pts = [(landmarks[i].x * width, landmarks[i].y * height) for i in indices]
        vertical = math.dist(pts[1], pts[5]) + math.dist(pts[2], pts[4])
        horizontal = math.dist(pts[0], pts[3])
        if horizontal <= 1e-6:
            return 0.0
        return vertical / (2.0 * horizontal)

    def _ear_threshold(self) -> float:
        if len(self._ear_history) < EAR_MIN_CALIBRATION:
            return EAR_FALLBACK_THRESHOLD
        open_level = float(np.percentile(self._ear_history, 80))
        return max(EAR_MIN_THRESHOLD, open_level * EAR_CLOSED_FACTOR)

    def _eyes_closed(self, ear: float, blink: float | None) -> bool:
        by_ear = ear < self._ear_threshold()
        if blink is None:
            return by_ear
        return blink >= BLINK_THRESHOLD or by_ear

    def _update_drowsy(self, eyes_closed: bool, now: float) -> bool:
        if eyes_closed:
            self._open_since = None
            if self._closed_since is None:
                self._closed_since = now
        elif self._closed_since is not None:
            # Mở mắt thoáng qua chưa đủ lâu thì vẫn coi là đang lim dim.
            if self._open_since is None:
                self._open_since = now
            if now - self._open_since >= REOPEN_GRACE_SECONDS:
                self._closed_since = None
                self._open_since = None
        return self._closed_since is not None and (now - self._closed_since) >= DROWSY_SECONDS

    def _update_too_close(self, face_ratio: float, now: float) -> bool:
        limit = CLOSE_FACE_RATIO - CLOSE_HYSTERESIS if self._was_too_close else CLOSE_FACE_RATIO
        if face_ratio > limit:
            if self._too_close_since is None:
                self._too_close_since = now
            self._was_too_close = (now - self._too_close_since) >= CLOSE_SECONDS
            return self._was_too_close
        self._too_close_since = None
        self._was_too_close = False
        return False

    @staticmethod
    def _head_pitch_ratio(landmarks) -> float:
        """Tỷ lệ (trán -> đầu mũi) / (đầu mũi -> cằm). Cúi gục đầu làm phần dưới ngắn lại nên tỷ lệ tăng vọt."""
        forehead_y = landmarks[10].y
        nose_y = landmarks[1].y
        chin_y = landmarks[152].y
        upper = max(0.0, nose_y - forehead_y)
        lower = chin_y - nose_y
        if lower <= 1e-4:
            return 3.0 if upper > 0.05 else 0.0
        return upper / lower

    @staticmethod
    def _face_width_ratio(landmarks) -> float:
        xs = [lm.x for lm in landmarks]
        ys = [lm.y for lm in landmarks]
        width_ratio = max(xs) - min(xs)
        height_ratio = max(ys) - min(ys)
        return max(width_ratio, height_ratio * 0.80)

    def _no_face_state(self, now: float) -> dict:
        if self._no_face_since is None:
            self._no_face_since = now
        self._closed_since = None
        self._open_since = None
        self._too_close_since = None
        self._was_too_close = False
        self._ear_window.clear()
        self._blink_window.clear()
        return {
            "face_detected": False,
            "is_away": (now - self._no_face_since) >= AWAY_SECONDS,
            "eyes_closed": False,
            "head_down": False,
            "is_drowsy": False,
            "is_too_close": False,
            "ear_value": 0.0,
            "blink_score": None,
            "head_ratio": 0.0,
            "face_ratio": 0.0,
        }

    # ------------------------------------------------------------------ vẽ
    @staticmethod
    def _state_color(state: dict) -> tuple[int, int, int]:
        """Màu BGR dịu mắt: đỏ hồng buồn ngủ, cam ngồi sát, xanh lá ổn."""
        if not state["face_detected"]:
            return (170, 170, 170)
        if state["is_drowsy"]:
            return (110, 90, 240)
        if state["is_too_close"]:
            return (60, 170, 250)
        return (120, 200, 90)

    def _draw_face(self, frame: np.ndarray, landmarks, state: dict) -> None:
        height, width = frame.shape[:2]
        color = self._state_color(state)
        oval = np.array(
            [[int(landmarks[i].x * width), int(landmarks[i].y * height)] for i in FACE_OVAL],
            dtype=np.int32,
        )
        cv2.polylines(frame, [oval], True, color, 2, cv2.LINE_AA)

        # Vẽ 4 góc khung bo quanh mặt giống camera thông minh
        xs = oval[:, 0]
        ys = oval[:, 1]
        pad = 14
        x1 = max(4, int(xs.min()) - pad)
        y1 = max(4, int(ys.min()) - pad)
        x2 = min(width - 5, int(xs.max()) + pad)
        y2 = min(height - 5, int(ys.max()) + pad)
        corner = max(12, min(26, (x2 - x1) // 5))
        for cx, cy, dx, dy in (
            (x1, y1, 1, 1),
            (x2, y1, -1, 1),
            (x1, y2, 1, -1),
            (x2, y2, -1, -1),
        ):
            cv2.line(frame, (cx, cy), (cx + dx * corner, cy), color, 3, cv2.LINE_AA)
            cv2.line(frame, (cx, cy), (cx, cy + dy * corner), color, 3, cv2.LINE_AA)

    def _draw_hud(self, frame: np.ndarray, state: dict) -> None:
        """Thông số kỹ thuật, chỉ hiện khi chạy chế độ kiểm tra (python src/vision.py)."""
        if not state["face_detected"]:
            label = "AWAY" if state["is_away"] else "NO FACE"
        elif state["is_drowsy"]:
            label = "DROWSY"
        elif state["eyes_closed"]:
            label = "EYES CLOSED"
        elif state["is_too_close"]:
            label = "TOO CLOSE"
        else:
            label = "FOCUSED"
        blink = state["blink_score"]
        blink_text = f"{blink:.2f}" if blink is not None else "-"
        text = (
            f"{label} | EAR {state['ear_value']:.2f} thr {self._ear_threshold():.2f}"
            f" | BLINK {blink_text} | HEAD {state['head_ratio']:.2f} | RATIO {state['face_ratio']:.2f}"
        )
        cv2.putText(frame, text, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 0), 3, cv2.LINE_AA)
        cv2.putText(frame, text, (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.5, self._state_color(state), 1, cv2.LINE_AA)


def _preview() -> None:
    """Chạy riêng file này để xem thông số nhận diện khi căn chỉnh ngưỡng."""
    api = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") else cv2.CAP_ANY
    capture = cv2.VideoCapture(0, api)
    if not capture.isOpened():
        capture = cv2.VideoCapture(0)
    if not capture.isOpened():
        print("Khong tim thay webcam.")
        return

    analyzer = StudyVisionAnalyzer(debug_overlay=True)
    print("Nhan Q tren cua so hinh de thoat.")
    try:
        while True:
            ok, frame = capture.read()
            if not ok or frame is None:
                print("Khong doc duoc khung hinh tu webcam.")
                break
            annotated, _ = analyzer.process_frame(frame)
            cv2.imshow("StudyGuard - debug", annotated)
            if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q")):
                break
    finally:
        capture.release()
        analyzer.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    _preview()
