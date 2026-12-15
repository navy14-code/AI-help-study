"""Phân tích khung hình webcam cho Trợ lý học tập thông minh.

Module này dùng MediaPipe Face Mesh để:
- tính EAR (độ mở mắt) và phát hiện buồn ngủ;
- ước lượng khoảng cách ngồi qua độ rộng khuôn mặt.
"""

from __future__ import annotations

import math
import time
from collections import deque

import cv2
import mediapipe as mp
import numpy as np


# Ngưỡng mặc định. Nhóm có thể sửa các hằng số này khi căn góc ngồi thực tế.
FRAME_WIDTH = 640
FRAME_HEIGHT = 480
EAR_THRESHOLD = 0.21
DROWSY_SECONDS = 2.5
CLOSE_FACE_RATIO = 0.38
CLOSE_SECONDS = 5.0

# 6 điểm quanh mỗi mắt, đúng thứ tự công thức EAR:
# góc ngoài, mí trên 1, mí trên 2, góc trong, mí dưới 2, mí dưới 1.
RIGHT_EYE = (33, 160, 158, 133, 153, 144)
LEFT_EYE = (362, 385, 387, 263, 373, 380)

# Viền mặt, đủ để người xem thấy "lưới" nhưng không vẽ cả 468 điểm.
FACE_OVAL = (
    10, 338, 297, 332, 284, 251, 389, 356, 454, 323, 361, 288,
    397, 365, 379, 378, 400, 377, 152, 148, 176, 149, 150, 136,
    172, 58, 132, 93, 234, 127, 162, 21, 54, 103, 67, 109,
)


class StudyVisionAnalyzer:
    """Đọc từng khung hình và trả về trạng thái tập trung của học sinh."""

    def __init__(
        self,
        ear_threshold: float = EAR_THRESHOLD,
        drowsy_seconds: float = DROWSY_SECONDS,
        close_ratio: float = CLOSE_FACE_RATIO,
        close_seconds: float = CLOSE_SECONDS,
    ) -> None:
        self.ear_threshold = ear_threshold
        self.drowsy_seconds = drowsy_seconds
        self.close_ratio = close_ratio
        self.close_seconds = close_seconds

        self._eyes_closed_since: float | None = None
        self._too_close_since: float | None = None
        self._ear_window: deque[float] = deque(maxlen=5)
        # Tạo mô hình lúc xử lý khung hình đầu tiên, cùng luồng với camera.
        # MediaPipe không cho dùng đồ thị nhận diện từ luồng khác luồng đã tạo nó.
        self._mesh = None

    def _ensure_mesh(self):
        """Mở Face Mesh nếu chưa có. static_image_mode=False để bám mặt giữa các khung."""
        if self._mesh is None:
            self._mesh = mp.solutions.face_mesh.FaceMesh(
                static_image_mode=False,
                max_num_faces=1,
                refine_landmarks=False,
                min_detection_confidence=0.5,
                min_tracking_confidence=0.5,
            )
        return self._mesh

    def process_frame(self, frame_bgr: np.ndarray) -> tuple[np.ndarray, dict]:
        """Xử lý một khung hình BGR và trả về (ảnh đã vẽ mốc, trạng thái).

        Ảnh vào được thu về 640x480 trước khi tính, để FPS ổn định trên máy thi.
        """
        if frame_bgr is None or frame_bgr.size == 0:
            blank = np.zeros((FRAME_HEIGHT, FRAME_WIDTH, 3), dtype=np.uint8)
            return blank, self._empty_state()

        frame = cv2.resize(frame_bgr, (FRAME_WIDTH, FRAME_HEIGHT))
        # Lật gương cho giống lúc học sinh nhìn vào webcam.
        frame = cv2.flip(frame, 1)

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        rgb.flags.writeable = False
        result = self._ensure_mesh().process(rgb)

        if not result.multi_face_landmarks:
            self._reset_timers()
            self._draw_hud(frame, self._empty_state())
            return frame, self._empty_state()

        landmarks = result.multi_face_landmarks[0].landmark
        ear_value = self._smooth_ear(self._average_ear(landmarks))
        face_ratio = self._face_width_ratio(landmarks)
        is_drowsy, is_too_close = self._update_timers(ear_value, face_ratio)

        state = {
            "face_detected": True,
            "is_drowsy": is_drowsy,
            "is_too_close": is_too_close,
            "ear_value": round(ear_value, 3),
            "face_ratio": round(face_ratio, 3),
        }
        self._draw_landmarks(frame, landmarks, state)
        self._draw_hud(frame, state)
        return frame, state

    def close(self) -> None:
        """Giải phóng mô hình Face Mesh khi thoát ứng dụng."""
        if self._mesh is not None:
            self._mesh.close()
            self._mesh = None

    def _average_ear(self, landmarks) -> float:
        """Trung bình EAR hai mắt. Một mắt bị khuất vẫn còn mắt kia để xét."""
        right = self._eye_aspect_ratio(landmarks, RIGHT_EYE)
        left = self._eye_aspect_ratio(landmarks, LEFT_EYE)
        return (right + left) / 2.0

    def _eye_aspect_ratio(self, landmarks, indices: tuple[int, ...]) -> float:
        """Tính EAR của một mắt theo công thức Soukupová & Čech.

        EAR = (khoảng dọc mí trên-dưới + khoảng dọc thứ hai) / (2 * khoảng ngang).
        Mắt mở thì EAR cao (thường trên 0.25). Mắt nhắm thì EAR tụt xuống dưới ngưỡng.
        """
        points = [(landmarks[i].x, landmarks[i].y) for i in indices]
        vertical_1 = math.dist(points[1], points[5])
        vertical_2 = math.dist(points[2], points[4])
        horizontal = math.dist(points[0], points[3])
        if horizontal <= 1e-6:
            return 0.0
        return (vertical_1 + vertical_2) / (2.0 * horizontal)

    def _smooth_ear(self, ear_value: float) -> float:
        """Lấy trung bình 5 khung gần nhất để EAR bớt nhảy khi đèn yếu."""
        self._ear_window.append(ear_value)
        return sum(self._ear_window) / len(self._ear_window)

    def _face_width_ratio(self, landmarks) -> float:
        """Tỷ lệ chiều rộng khuôn mặt so với chiều rộng khung hình.

        Tọa độ x của MediaPipe đã nằm trong khoảng 0..1 theo bề ngang ảnh,
        nên (max_x - min_x) chính là tỷ lệ cần so với ngưỡng 0.38.
        Càng cúi sát webcam, khuôn mặt càng chiếm rộng khung hình.
        """
        xs = [landmark.x for landmark in landmarks]
        return max(xs) - min(xs)

    def _update_timers(self, ear_value: float, face_ratio: float) -> tuple[bool, bool]:
        """Chỉ bật cờ khi tình trạng kéo dài đủ lâu, tránh báo nhầm một cái chớp mắt."""
        now = time.monotonic()

        if ear_value < self.ear_threshold:
            if self._eyes_closed_since is None:
                self._eyes_closed_since = now
            is_drowsy = (now - self._eyes_closed_since) >= self.drowsy_seconds
        else:
            self._eyes_closed_since = None
            is_drowsy = False

        if face_ratio > self.close_ratio:
            if self._too_close_since is None:
                self._too_close_since = now
            is_too_close = (now - self._too_close_since) >= self.close_seconds
        else:
            self._too_close_since = None
            is_too_close = False

        return is_drowsy, is_too_close

    def _reset_timers(self) -> None:
        """Mất khuôn mặt thì xóa đồng hồ, không tính thời gian ngáp lúc không có người."""
        self._eyes_closed_since = None
        self._too_close_since = None
        self._ear_window.clear()

    def _empty_state(self) -> dict:
        return {
            "face_detected": False,
            "is_drowsy": False,
            "is_too_close": False,
            "ear_value": 0.0,
            "face_ratio": 0.0,
        }

    def _draw_landmarks(self, frame: np.ndarray, landmarks, state: dict) -> None:
        """Vẽ viền mặt, điểm mắt và khung mặt. Màu đổi theo trạng thái."""
        color = self._state_color(state)
        height, width = frame.shape[:2]

        oval = []
        for index in FACE_OVAL:
            landmark = landmarks[index]
            oval.append([int(landmark.x * width), int(landmark.y * height)])
        cv2.polylines(
            frame,
            [np.array(oval, dtype=np.int32)],
            isClosed=True,
            color=color,
            thickness=1,
            lineType=cv2.LINE_AA,
        )

        for index in RIGHT_EYE + LEFT_EYE:
            landmark = landmarks[index]
            center = (int(landmark.x * width), int(landmark.y * height))
            cv2.circle(frame, center, 2, color, -1, lineType=cv2.LINE_AA)

        xs = [landmark.x for landmark in landmarks]
        ys = [landmark.y for landmark in landmarks]
        x1 = max(0, int(min(xs) * width))
        y1 = max(0, int(min(ys) * height))
        x2 = min(width - 1, int(max(xs) * width))
        y2 = min(height - 1, int(max(ys) * height))
        cv2.rectangle(frame, (x1, y1), (x2, y2), color, 2, lineType=cv2.LINE_AA)

    def _draw_hud(self, frame: np.ndarray, state: dict) -> None:
        """Chữ trên ảnh chỉ dùng ASCII vì font của OpenCV không vẽ được dấu tiếng Việt."""
        if not state["face_detected"]:
            label = "NO FACE"
        elif state["is_drowsy"]:
            label = "DROWSY"
        elif state["is_too_close"]:
            label = "TOO CLOSE"
        else:
            label = "FOCUSED"
        text = f"{label}  EAR {state['ear_value']:.2f}  RATIO {state['face_ratio']:.2f}"
        cv2.putText(
            frame,
            text,
            (12, 28),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.55,
            self._state_color(state),
            2,
            cv2.LINE_AA,
        )

    def _state_color(self, state: dict) -> tuple[int, int, int]:
        """Màu BGR: đỏ buồn ngủ, vàng ngồi sát, xanh đang tập trung."""
        if not state["face_detected"]:
            return (160, 160, 160)
        if state["is_drowsy"]:
            return (70, 70, 220)
        if state["is_too_close"]:
            return (40, 190, 230)
        return (90, 170, 90)


def _preview() -> None:
    """Chạy riêng file này để xem mốc khuôn mặt, không cần mở giao diện chính."""
    api = cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") else cv2.CAP_ANY
    capture = cv2.VideoCapture(0, api)
    if not capture.isOpened():
        capture = cv2.VideoCapture(0)
    if not capture.isOpened():
        print("Không tìm thấy webcam.")
        return

    analyzer = StudyVisionAnalyzer()
    print("Nhấn Q trên cửa sổ hình để thoát.")
    try:
        while True:
            ok, frame = capture.read()
            if not ok or frame is None:
                print("Không đọc được khung hình từ webcam.")
                break
            annotated, state = analyzer.process_frame(frame)
            cv2.imshow("Trợ lý học tập thông minh - nhận diện", annotated)
            if cv2.waitKey(1) & 0xFF in (ord("q"), ord("Q")):
                break
            _ = state
    finally:
        capture.release()
        analyzer.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    _preview()
