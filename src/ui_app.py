"""Giao diện Trợ lý học tập thông minh: webcam, trạng thái và Pomodoro."""

from __future__ import annotations

import ctypes
import os
import threading
import time

# Đặt DPI trước khi Tkinter tạo cửa sổ, nếu không chữ bị mờ trên màn hình Windows.
if os.name == "nt":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except OSError:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except OSError:
            pass

import cv2
import customtkinter as ctk
from PIL import Image
try:
    import pyttsx3
except ImportError:
    pyttsx3 = None

STUDY_SECONDS = 25 * 60
BREAK_SECONDS = 5 * 60
ALERT_GAP_SECONDS = 8.0

class StudyGuardApp(ctk.CTk):
    """Cửa sổ chính. Camera chạy ở luồng riêng; Tkinter chỉ việc vẽ."""

    def __init__(self, vision_analyzer) -> None:
        super().__init__()
        self.vision = vision_analyzer

        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")

        self.title("Trợ lý học tập thông minh")
        self.configure(fg_color="#F3F6F8")
        self.minsize(1040, 700)
        self.geometry("1080x720")

        self._alive = True
        self._lock = threading.Lock()
        self._latest = {"frame": None, "state": None, "error": None, "seq": 0}
        self._shown_seq = -1
        self._photo = None
        self._thread: threading.Thread | None = None

        self.phase = "study"
        self.study_seconds = STUDY_SECONDS
        self.break_seconds = BREAK_SECONDS
        self.remaining = self.study_seconds
        self.timer_running = False
        self._phase_deadline = time.monotonic() + self.remaining
        self._last_alert = 0.0
        self._tts_lock = threading.Lock()

        self._font_title = ctk.CTkFont(family="Segoe UI", size=22, weight="bold")
        self._font_body = ctk.CTkFont(family="Segoe UI", size=14)
        self._font_small = ctk.CTkFont(family="Segoe UI", size=12)
        self._font_timer = ctk.CTkFont(family="Consolas", size=36, weight="bold")
        self._font_badge = ctk.CTkFont(family="Segoe UI", size=18, weight="bold")

        self._build_layout()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._thread = threading.Thread(target=self._camera_loop, name="studyguard-camera", daemon=True)
        self._thread.start()
        self.after(50, self._poll_camera)
        self.after(200, self._tick_pomodoro)

    def _build_layout(self) -> None:
        """Dựng thanh tiêu đề, khung webcam và cột trạng thái / Pomodoro."""
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="#FFFFFF", corner_radius=0, height=84)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.grid(row=0, column=0, sticky="w", padx=20, pady=14)
        ctk.CTkLabel(titles, text="Trợ lý học tập thông minh", font=self._font_title, text_color="#1E3A4C").pack(anchor="w")
        ctk.CTkLabel(
            titles,
            text="Nhắc tập trung và nghỉ đúng lúc cho học sinh lớp 9",
            font=self._font_small,
            text_color="#5C6B76",
        ).pack(anchor="w")

        ctk.CTkLabel(
            header,
            text="Giữ tư thế đúng · Tránh buồn ngủ",
            font=self._font_body,
            text_color="#1E4E6B",
        ).grid(row=0, column=1, sticky="e", padx=20, pady=14)

        self.video_label = ctk.CTkLabel(
            self,
            text="Đang mở webcam...",
            width=640,
            height=480,
            fg_color="#D9E2EA",
            corner_radius=16,
            font=self._font_body,
            text_color="#1E3A4C",
        )
        self.video_label.grid(row=1, column=0, padx=(20, 10), pady=20, sticky="n")

        self.grid_columnconfigure(1, minsize=340)
        side = ctk.CTkFrame(self, fg_color="#FFFFFF", corner_radius=16)
        side.grid(row=1, column=1, padx=(10, 20), pady=20, sticky="nsew")

        ctk.CTkLabel(side, text="Trạng thái", font=self._font_body, text_color="#5C6B76").pack(anchor="w", padx=16, pady=(16, 6))
        self.status_badge = ctk.CTkLabel(
            side,
            text="Đang chờ khuôn mặt",
            font=self._font_badge,
            fg_color="#EEF2F5",
            text_color="#4B5563",
            corner_radius=12,
            height=72,
            wraplength=280,
        )
        self.status_badge.pack(fill="x", padx=16)

        self.detail_label = ctk.CTkLabel(
            side,
            text="Hãy ngồi đối diện camera.",
            font=self._font_small,
            text_color="#5C6B76",
            wraplength=290,
            justify="left",
        )
        self.detail_label.pack(anchor="w", padx=16, pady=(8, 4))

        metrics = ctk.CTkFrame(side, fg_color="#F7FAFC", corner_radius=12)
        metrics.pack(fill="x", padx=16, pady=(8, 4))
        self.ear_label = ctk.CTkLabel(metrics, text="EAR (độ mở mắt): —", font=self._font_small, text_color="#1E3A4C")
        self.ear_label.pack(anchor="w", padx=12, pady=(8, 0))
        self.ratio_label = ctk.CTkLabel(metrics, text="Tỷ lệ khuôn mặt: —", font=self._font_small, text_color="#1E3A4C")
        self.ratio_label.pack(anchor="w", padx=12, pady=(2, 8))

        hint = (
            f"Buồn ngủ khi EAR < {self.vision.ear_threshold:g} liên tục {self.vision.drowsy_seconds:g} giây.\n"
            f"Ngồi sát khi tỷ lệ mặt > {self.vision.close_ratio:g} liên tục {self.vision.close_seconds:g} giây."
        )
        ctk.CTkLabel(side, text=hint, font=self._font_small, text_color="#7A8792", wraplength=290, justify="left").pack(
            anchor="w", padx=16, pady=(4, 8)
        )

        ctk.CTkLabel(side, text="Cài đặt thời gian", font=self._font_body, text_color="#5C6B76").pack(anchor="w", padx=16, pady=(8, 0))
        time_settings = ctk.CTkFrame(side, fg_color="#F7FAFC", corner_radius=12)
        time_settings.pack(fill="x", padx=16, pady=(4, 8))

        study_row = ctk.CTkFrame(time_settings, fg_color="transparent")
        study_row.pack(fill="x", padx=10, pady=(8, 2))
        ctk.CTkLabel(study_row, text="Học (phút)", font=self._font_small, text_color="#1E3A4C").pack(side="left")
        self.study_entry = ctk.CTkEntry(study_row, width=70, height=30, justify="center")
        self.study_entry.insert(0, str(STUDY_SECONDS // 60))
        self.study_entry.pack(side="right")

        break_row = ctk.CTkFrame(time_settings, fg_color="transparent")
        break_row.pack(fill="x", padx=10, pady=2)
        ctk.CTkLabel(break_row, text="Nghỉ (phút)", font=self._font_small, text_color="#1E3A4C").pack(side="left")
        self.break_entry = ctk.CTkEntry(break_row, width=70, height=30, justify="center")
        self.break_entry.insert(0, str(BREAK_SECONDS // 60))
        self.break_entry.pack(side="right")

        ctk.CTkButton(
            time_settings,
            text="Áp dụng thời gian",
            height=32,
            command=self._apply_timer_settings,
        ).pack(fill="x", padx=10, pady=(6, 8))
        self.timer_settings_status = ctk.CTkLabel(
            time_settings,
            text="",
            font=self._font_small,
            text_color="#1F7A4D",
        )
        self.timer_settings_status.pack(anchor="w", padx=10, pady=(0, 8))

        ctk.CTkLabel(side, text="Pomodoro", font=self._font_body, text_color="#5C6B76").pack(anchor="w", padx=16, pady=(8, 0))
        self.phase_label = ctk.CTkLabel(side, text="Sẵn sàng học", font=self._font_body, text_color="#1E4E6B")
        self.phase_label.pack(anchor="w", padx=16)
        self.timer_label = ctk.CTkLabel(side, text="25:00", font=self._font_timer, text_color="#1E3A4C")
        self.timer_label.pack(anchor="w", padx=16, pady=(0, 4))
        self.timer_summary = ctk.CTkLabel(
            side,
            text=f"Học {STUDY_SECONDS // 60} phút  ·  Nghỉ {BREAK_SECONDS // 60} phút",
            font=self._font_small,
            text_color="#7A8792",
        )
        self.timer_summary.pack(anchor="w", padx=16)

        buttons = ctk.CTkFrame(side, fg_color="transparent")
        buttons.pack(fill="x", padx=16, pady=(10, 4))
        self.btn_start = ctk.CTkButton(
            buttons,
            text="Bắt đầu phiên học AI",
            fg_color="#2F6F4E",
            hover_color="#275C41",
            command=self._on_start,
        )
        self.btn_start.pack(fill="x", pady=(0, 6))
        self.btn_pause = ctk.CTkButton(
            buttons,
            text="Tạm dừng",
            fg_color="#8A7340",
            hover_color="#735F34",
            command=self._on_pause,
        )
        self.btn_pause.pack(fill="x", pady=(0, 6))
        self.btn_reset = ctk.CTkButton(
            buttons,
            text="Đặt lại",
            fg_color="#6B7280",
            hover_color="#4B5563",
            command=self._on_reset,
        )
        self.btn_reset.pack(fill="x")

    def _apply_timer_settings(self) -> None:
        """Áp dụng thời lượng học và nghỉ do người dùng nhập."""
        try:
            study_minutes = int(self.study_entry.get().strip())
            break_minutes = int(self.break_entry.get().strip())
        except ValueError:
            self.timer_settings_status.configure(text="Vui lòng nhập số phút.", text_color="#9B2C2C")
            return
        if not (1 <= study_minutes <= 180 and 1 <= break_minutes <= 60):
            self.timer_settings_status.configure(
                text="Học: 1–180 phút; nghỉ: 1–60 phút.",
                text_color="#9B2C2C",
            )
            return

        self.study_seconds = study_minutes * 60
        self.break_seconds = break_minutes * 60
        self.timer_running = False
        self.phase = "study"
        self.remaining = self.study_seconds
        self._phase_deadline = time.monotonic() + self.remaining
        self.btn_start.configure(text="Bắt đầu phiên học AI")
        self.phase_label.configure(text="Sẵn sàng học")
        self._update_timer_label()
        self.timer_summary.configure(
            text=f"Học {study_minutes} phút  ·  Nghỉ {break_minutes} phút"
        )
        self.timer_settings_status.configure(
            text=f"Đã đặt học {study_minutes} phút, nghỉ {break_minutes} phút.",
            text_color="#1F7A4D",
        )

    def _on_start(self) -> None:
        """Bắt đầu hoặc tiếp tục phiên học."""
        if self.remaining <= 0:
            self.remaining = self.study_seconds if self.phase == "study" else self.break_seconds
        self._phase_deadline = time.monotonic() + self.remaining
        self.timer_running = True
        self.btn_start.configure(text="Tiếp tục")
        self._refresh_phase_label()

    def _on_pause(self) -> None:
        """Giữ nguyên số phút còn lại, tắt tiếng cảnh báo cho đến khi học tiếp."""
        if not self.timer_running:
            return
        self.remaining = max(0, int(round(self._phase_deadline - time.monotonic())))
        self.timer_running = False
        self.phase_label.configure(text="Đang tạm dừng")
        self._update_timer_label()

    def _on_reset(self) -> None:
        """Đưa đồng hồ về thời gian học đã chọn và dừng phiên."""
        self.timer_running = False
        self.phase = "study"
        self.remaining = self.study_seconds
        self._phase_deadline = time.monotonic() + self.remaining
        self.btn_start.configure(text="Bắt đầu phiên học AI")
        self.timer_label.configure(text_color="#1E3A4C")
        self.phase_label.configure(text="Sẵn sàng học")
        self._update_timer_label()

    def _tick_pomodoro(self) -> None:
        """Cập nhật đồng hồ theo thời gian thật, không trừ 1 mỗi lần hẹn giờ (tránh bị trễ)."""
        if not self._alive:
            return
        if self.timer_running:
            left = int(round(self._phase_deadline - time.monotonic()))
            if left <= 0:
                self._switch_phase()
            else:
                self.remaining = left
                self._update_timer_label()
        self.after(200, self._tick_pomodoro)

    def _switch_phase(self) -> None:
        """Hết giờ học thì sang giờ nghỉ, và ngược lại. Có thông báo bằng giọng nói."""
        if self.phase == "study":
            message = "Hết giờ học. Hãy nghỉ ngơi."
            self.phase = "break"
            self.remaining = self.break_seconds
        else:
            message = "Hết giờ nghỉ. Đã đến lúc bắt đầu học."
            self.phase = "study"
            self.remaining = self.study_seconds
        self._phase_deadline = time.monotonic() + self.remaining
        self._refresh_phase_label()
        self._update_timer_label()
        self._play_alert(message)

    def _refresh_phase_label(self) -> None:
        if self.phase == "study":
            self.phase_label.configure(text="Đang trong phiên học")
            self.timer_label.configure(text_color="#1E3A4C")
        else:
            self.phase_label.configure(text="Đang nghỉ ngơi")
            self.timer_label.configure(text_color="#1E4E6B")

    def _update_timer_label(self) -> None:
        seconds = max(0, self.remaining)
        minutes, secs = divmod(seconds, 60)
        self.timer_label.configure(text=f"{minutes:02d}:{secs:02d}")

    def _camera_loop(self) -> None:
        """Mở webcam và chạy Face Mesh ngoài luồng giao diện để cửa sổ không bị đơ."""
        if os.name == "nt":
            try:
                ctypes.windll.ole32.CoInitializeEx(None, 0x2)
            except OSError:
                pass

        capture = None
        try:
            capture = self._open_camera()
            if capture is None:
                self._publish(error="Không tìm thấy webcam. Hãy kiểm tra camera và quyền riêng tư của Windows.")
                return

            failures = 0
            while self._alive:
                ok, frame = capture.read()
                if not ok or frame is None:
                    failures += 1
                    if failures >= 15:
                        self._publish(
                            error="Webcam ngắt kết nối hoặc không trả về hình.",
                            clear_frame=True,
                        )
                    time.sleep(0.1)
                    continue
                failures = 0
                try:
                    annotated, state = self.vision.process_frame(frame)
                except Exception as exc:
                    self._publish(error=f"Lỗi xử lý hình: {exc}")
                    time.sleep(0.2)
                    continue
                self._publish(frame=annotated, state=state, error=None)
        finally:
            if capture is not None:
                capture.release()
            if os.name == "nt":
                try:
                    ctypes.windll.ole32.CoUninitialize()
                except OSError:
                    pass

    def _open_camera(self):
        """Thử DirectShow trước (nhanh trên Windows), rồi tới cách mở mặc định."""
        candidates = []
        if os.name == "nt" and hasattr(cv2, "CAP_DSHOW"):
            candidates.append(cv2.CAP_DSHOW)
        candidates.append(cv2.CAP_ANY)
        for api in candidates:
            capture = cv2.VideoCapture(0, api)
            if capture.isOpened():
                capture.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
                capture.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
                capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
                return capture
            capture.release()
        return None

    def _publish(self, frame=None, state=None, error=None, clear_frame: bool = False) -> None:
        with self._lock:
            if clear_frame:
                self._latest["frame"] = None
                self._latest["state"] = None
            if frame is not None:
                self._latest["frame"] = frame
            if state is not None:
                self._latest["state"] = dict(state)
            self._latest["error"] = error
            self._latest["seq"] += 1

    def _poll_camera(self) -> None:
        """Lấy khung hình mới nhất từ luồng camera và vẽ lên giao diện."""
        if not self._alive:
            return
        with self._lock:
            seq = self._latest["seq"]
            error = self._latest["error"]
            frame = None if self._latest["frame"] is None else self._latest["frame"]
            state = None if self._latest["state"] is None else dict(self._latest["state"])

        if error and frame is None:
            self._photo = None
            self.video_label.configure(text=error, image="", fg_color="#F8E8E8")
        elif frame is not None and seq != self._shown_seq:
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            image = Image.fromarray(rgb)
            self._photo = ctk.CTkImage(light_image=image, dark_image=image, size=(640, 480))
            self.video_label.configure(image=self._photo, text="", fg_color="#D9E2EA")
            self._shown_seq = seq

        if state is not None:
            self._apply_state(state)
            self._maybe_alert(state)

        self.after(50, self._poll_camera)

    def _apply_state(self, state: dict) -> None:
        """Đổi màu bảng trạng thái: xanh tập trung, vàng ngồi sát, đỏ buồn ngủ."""
        ear_text = f"{state['ear_value']:.2f}" if state["face_detected"] else "—"
        ratio_text = f"{state['face_ratio']:.2f}" if state["face_detected"] else "—"
        self.ear_label.configure(text=f"EAR (độ mở mắt): {ear_text}")
        self.ratio_label.configure(text=f"Tỷ lệ khuôn mặt: {ratio_text}")

        if not state["face_detected"]:
            self._set_badge("Chưa thấy khuôn mặt", "#EEF2F5", "#4B5563", "Ngồi vào giữa khung hình, nhìn về phía màn hình.")
        elif state["is_drowsy"] and state["is_too_close"]:
            self._set_badge("Phát hiện buồn ngủ", "#FDECEC", "#9B2C2C", "Mắt đang nhắm và mặt đang quá gần màn hình.")
        elif state["is_drowsy"]:
            self._set_badge("Phát hiện buồn ngủ", "#FDECEC", "#9B2C2C", "Mắt nhắm quá lâu. Hãy mở mắt hoặc nghỉ một lát.")
        elif state["is_too_close"]:
            self._set_badge("Cúi quá sát màn hình", "#FFF6DE", "#8A5A00", "Ngả người ra, giữ khoảng một cánh tay tới màn hình.")
        else:
            self._set_badge("Đang tập trung", "#E5F4EA", "#1F7A4D", "Tư thế ổn. Tiếp tục giữ khoảng cách và mắt mở.")

    def _set_badge(self, title: str, background: str, color: str, detail: str) -> None:
        self.status_badge.configure(text=title, fg_color=background, text_color=color)
        self.detail_label.configure(text=detail)

    def _maybe_alert(self, state: dict) -> None:
        """Cảnh báo bằng giọng nói tối đa một lần mỗi 8 giây, chỉ trong pha học."""
        if not self.timer_running or self.phase != "study":
            return
        if not (state["is_drowsy"] or state["is_too_close"]):
            return
        now = time.monotonic()
        if now - self._last_alert < ALERT_GAP_SECONDS:
            return
        if state["is_drowsy"] and state["is_too_close"]:
            message = "Cảnh báo. Bạn đang buồn ngủ và ngồi quá sát màn hình."
        elif state["is_drowsy"]:
            message = "Cảnh báo buồn ngủ. Hãy mở mắt và nghỉ ngơi."
        else:
            message = "Cảnh báo. Hãy ngả người ra và giữ khoảng cách với màn hình."
        self._play_alert(message)

    def _play_alert(self, message: str | None = None) -> None:
        """Đọc cảnh báo bằng giọng nói trên luồng riêng."""
        self._last_alert = time.monotonic()
        if message is None:
            if self.phase == "study":
                message = "Hết giờ học. Hãy nghỉ ngơi."
            else:
                message = "Hết giờ nghỉ. Đã đến lúc bắt đầu học."
        threading.Thread(
            target=self._speak,
            args=(message,),
            name="studyguard-tts",
            daemon=True,
        ).start()

    def _speak(self, message: str) -> None:
        if pyttsx3 is None:
            return
        with self._tts_lock:
            try:
                engine = pyttsx3.init()
                engine.setProperty("rate", 175)
                engine.say(message)
                engine.runAndWait()
                engine.stop()
            except (RuntimeError, OSError):
                pass

    def _on_close(self) -> None:
        """Dừng luồng camera rồi mới đóng cửa sổ, để đèn webcam tắt theo."""
        if not self._alive:
            return
        self._alive = False
        self.timer_running = False
        if self._thread is not None:
            self._thread.join(timeout=2.0)
        try:
            self.vision.close()
        except Exception:
            pass
        self.destroy()


if __name__ == "__main__":
    print("Hãy chạy file chính: python src/main.py")
