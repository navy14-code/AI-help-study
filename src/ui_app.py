"""Giao diện StudyGuard Lite: webcam, trạng thái, Pomodoro và kích hoạt bản quyền."""

from __future__ import annotations

import ctypes
import os
import sys
import threading
import time
import winsound
from pathlib import Path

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

STUDY_SECONDS = 25 * 60
BREAK_SECONDS = 5 * 60
ALERT_GAP_SECONDS = 8.0

# Bảng giá mẫu cho phần thuyết trình, không nối cổng thanh toán thật.
PRICE_MONTH = "29.000đ"
PRICE_EXAM = "79.000đ"


def asset_path(name: str) -> Path:
    """Tìm file trong thư mục assets cả khi chạy source lẫn khi đóng gói PyInstaller."""
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS"))
    else:
        base = Path(__file__).resolve().parent.parent
    return base / "assets" / name


class StudyGuardApp(ctk.CTk):
    """Cửa sổ chính. Camera chạy ở luồng riêng; Tkinter chỉ việc vẽ."""

    def __init__(self, trial_manager, vision_analyzer) -> None:
        super().__init__()
        self.trial = trial_manager
        self.vision = vision_analyzer

        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")

        self.title("StudyGuard Lite v1.0")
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
        self.remaining = STUDY_SECONDS
        self.timer_running = False
        self._phase_deadline = time.monotonic() + self.remaining
        self._last_alert = 0.0
        self._upgrade_win: ctk.CTkToplevel | None = None

        self._font_title = ctk.CTkFont(family="Segoe UI", size=22, weight="bold")
        self._font_body = ctk.CTkFont(family="Segoe UI", size=14)
        self._font_small = ctk.CTkFont(family="Segoe UI", size=12)
        self._font_timer = ctk.CTkFont(family="Consolas", size=36, weight="bold")
        self._font_badge = ctk.CTkFont(family="Segoe UI", size=18, weight="bold")

        self._build_layout()
        self._apply_license()
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._thread = threading.Thread(target=self._camera_loop, name="studyguard-camera", daemon=True)
        self._thread.start()
        self.after(50, self._poll_camera)
        self.after(200, self._tick_pomodoro)
        # Popup kích hoạt chỉ hiện khi đã hết hạn, sau khi cửa sổ chính đã hiện.
        self.after(400, self._show_lock_popup_if_needed)

    def _build_layout(self) -> None:
        """Dựng thanh bản quyền, khung webcam và cột trạng thái / Pomodoro."""
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="#FFFFFF", corner_radius=0, height=84)
        header.grid(row=0, column=0, columnspan=2, sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.grid(row=0, column=0, sticky="w", padx=20, pady=14)
        ctk.CTkLabel(titles, text="StudyGuard Lite", font=self._font_title, text_color="#1E3A4C").pack(anchor="w")
        ctk.CTkLabel(
            titles,
            text="Nhắc tập trung và nghỉ đúng lúc cho học sinh lớp 9",
            font=self._font_small,
            text_color="#5C6B76",
        ).pack(anchor="w")

        license_box = ctk.CTkFrame(header, fg_color="transparent")
        license_box.grid(row=0, column=1, sticky="e", padx=20, pady=14)
        self.license_label = ctk.CTkLabel(license_box, text="", font=self._font_body, text_color="#1E4E6B")
        self.license_label.pack(anchor="e")
        self.btn_upgrade = ctk.CTkButton(
            license_box,
            text="Nâng cấp Gói Tháng / Nhập Key",
            font=self._font_small,
            height=32,
            command=self._open_upgrade_dialog,
        )
        self.btn_upgrade.pack(anchor="e", pady=(6, 0))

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

        ctk.CTkLabel(side, text="Pomodoro", font=self._font_body, text_color="#5C6B76").pack(anchor="w", padx=16, pady=(8, 0))
        self.phase_label = ctk.CTkLabel(side, text="Sẵn sàng học", font=self._font_body, text_color="#1E4E6B")
        self.phase_label.pack(anchor="w", padx=16)
        self.timer_label = ctk.CTkLabel(side, text="25:00", font=self._font_timer, text_color="#1E3A4C")
        self.timer_label.pack(anchor="w", padx=16, pady=(0, 4))
        ctk.CTkLabel(side, text="Học 25 phút  ·  Nghỉ 5 phút", font=self._font_small, text_color="#7A8792").pack(anchor="w", padx=16)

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

        self.lock_label = ctk.CTkLabel(
            side,
            text="",
            font=self._font_small,
            text_color="#9B2C2C",
            wraplength=290,
            justify="left",
            height=36,
        )
        self.lock_label.pack(anchor="w", padx=16, pady=(8, 12))

    def _apply_license(self, status: dict | None = None) -> None:
        """Cập nhật dòng bản quyền và khóa nút bắt đầu nếu hết hạn dùng thử."""
        if status is None:
            status = self.trial.check_status()
        if status["is_licensed"]:
            self.license_label.configure(text="Đã kích hoạt Gói Tháng", text_color="#1F7A4D")
        elif status["is_active"]:
            self.license_label.configure(
                text=f"Dùng thử miễn phí: còn {status['days_left']} ngày",
                text_color="#1E4E6B",
            )
        else:
            self.license_label.configure(text="Đã hết hạn dùng thử", text_color="#9B2C2C")

        if status["is_active"]:
            self.btn_start.configure(state="normal")
            self.lock_label.configure(text="")
        else:
            self.timer_running = False
            self.btn_start.configure(state="disabled")
            self.lock_label.configure(text="Hết 3 ngày dùng thử. Hãy nhập Key để bắt đầu phiên học.")
            self.phase_label.configure(text="Phiên học đang khóa")

    def _show_lock_popup_if_needed(self) -> None:
        status = self.trial.check_status()
        if not status["is_active"]:
            self._open_upgrade_dialog()

    def _open_upgrade_dialog(self) -> None:
        """Cửa sổ bảng giá mẫu và ô nhập License Key."""
        if self._upgrade_win is not None and self._upgrade_win.winfo_exists():
            self._upgrade_win.focus()
            return

        dialog = ctk.CTkToplevel(self)
        self._upgrade_win = dialog
        dialog.title("Nâng cấp StudyGuard Lite")
        dialog.configure(fg_color="#F3F6F8")
        dialog.resizable(False, False)
        dialog.transient(self)
        self.update_idletasks()
        dialog.geometry(f"460x640+{self.winfo_rootx() + 80}+{self.winfo_rooty() + 40}")
        dialog.lift()
        dialog.focus_force()
        dialog.grab_set()

        ctk.CTkLabel(dialog, text="Chọn gói và nhập mã kích hoạt", font=self._font_title, text_color="#1E3A4C").pack(
            anchor="w", padx=20, pady=(18, 4)
        )
        ctk.CTkLabel(
            dialog,
            text="Bản demo cho bài thi: thanh toán chỉ là bảng giá mẫu. Nhập đúng mã là mở khóa ngay.",
            font=self._font_small,
            text_color="#5C6B76",
            wraplength=410,
            justify="left",
        ).pack(anchor="w", padx=20, pady=(0, 10))

        self._price_card(dialog, "Gói Tháng", PRICE_MONTH, "Theo dõi tập trung trong 1 tháng ôn tập.").pack(fill="x", padx=20, pady=4)
        self._price_card(dialog, "Gói ôn thi 3 tháng", PRICE_EXAM, "Dùng xuyên suốt kỳ thi vào lớp 10.").pack(fill="x", padx=20, pady=4)

        ctk.CTkLabel(dialog, text="License Key", font=self._font_body, text_color="#1E3A4C").pack(anchor="w", padx=20, pady=(14, 4))
        self.key_entry = ctk.CTkEntry(dialog, placeholder_text="Ví dụ: SG9-VIP-2026", height=38, font=self._font_body)
        self.key_entry.pack(fill="x", padx=20)
        self.key_entry.bind("<Return>", lambda _event: self._submit_key())

        self.key_result = ctk.CTkLabel(dialog, text="", font=self._font_small, text_color="#5C6B76", wraplength=410, justify="left")
        self.key_result.pack(anchor="w", padx=20, pady=(8, 4))

        ctk.CTkButton(dialog, text="Kích hoạt", command=self._submit_key).pack(fill="x", padx=20, pady=(4, 6))
        ctk.CTkButton(
            dialog,
            text="Đóng",
            fg_color="#6B7280",
            hover_color="#4B5563",
            command=dialog.destroy,
        ).pack(fill="x", padx=20, pady=(0, 8))
        ctk.CTkLabel(
            dialog,
            text="Mã demo nằm trong README.md, mục Mã kích hoạt.",
            font=self._font_small,
            text_color="#7A8792",
        ).pack(anchor="w", padx=20)

    def _price_card(self, parent, title: str, price: str, detail: str) -> ctk.CTkFrame:
        card = ctk.CTkFrame(parent, fg_color="#FFFFFF", corner_radius=12)
        ctk.CTkLabel(card, text=title, font=self._font_body, text_color="#1E3A4C").pack(anchor="w", padx=14, pady=(10, 0))
        ctk.CTkLabel(card, text=price, font=self._font_title, text_color="#1E4E6B").pack(anchor="w", padx=14)
        ctk.CTkLabel(card, text=detail, font=self._font_small, text_color="#5C6B76").pack(anchor="w", padx=14, pady=(0, 10))
        return card

    def _submit_key(self) -> None:
        """Gửi mã sang TrialManager và mở lại nút học nếu mã đúng."""
        key = self.key_entry.get()
        if self.trial.activate_license(key):
            self.key_result.configure(text="Kích hoạt thành công. Bạn có thể bắt đầu phiên học.", text_color="#1F7A4D")
            self._apply_license()
        else:
            self.key_result.configure(text="Mã không hợp lệ. Kiểm tra lại từng ký tự.", text_color="#9B2C2C")

    def _on_start(self) -> None:
        """Bắt đầu hoặc tiếp tục phiên học. Không chạy khi hết hạn dùng thử."""
        status = self.trial.check_status()
        self._apply_license(status)
        if not status["is_active"]:
            self._open_upgrade_dialog()
            return
        if self.remaining <= 0:
            self.remaining = STUDY_SECONDS if self.phase == "study" else BREAK_SECONDS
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
        """Đưa đồng hồ về 25:00 và dừng phiên."""
        self.timer_running = False
        self.phase = "study"
        self.remaining = STUDY_SECONDS
        self._phase_deadline = time.monotonic() + self.remaining
        self.btn_start.configure(text="Bắt đầu phiên học AI")
        self.timer_label.configure(text_color="#1E3A4C")
        status = self.trial.check_status()
        if status["is_active"]:
            self.phase_label.configure(text="Sẵn sàng học")
        else:
            self.phase_label.configure(text="Phiên học đang khóa")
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
        """Hết giờ học thì sang giờ nghỉ, và ngược lại. Có một tiếng chuông ngắn."""
        if self.phase == "study":
            self.phase = "break"
            self.remaining = BREAK_SECONDS
        else:
            self.phase = "study"
            self.remaining = STUDY_SECONDS
        self._phase_deadline = time.monotonic() + self.remaining
        self._refresh_phase_label()
        self._update_timer_label()
        self._play_alert()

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
        """Kêu tối đa một lần mỗi 8 giây, chỉ trong lúc đồng hồ học đang chạy."""
        if not self.timer_running or self.phase != "study":
            return
        if not (state["is_drowsy"] or state["is_too_close"]):
            return
        now = time.monotonic()
        if now - self._last_alert < ALERT_GAP_SECONDS:
            return
        self._play_alert()

    def _play_alert(self) -> None:
        """Ưu tiên file assets/alert.wav. Không có file thì dùng tiếng Beep của Windows."""
        self._last_alert = time.monotonic()
        wav = asset_path("alert.wav")
        try:
            if wav.is_file():
                flags = winsound.SND_FILENAME | winsound.SND_ASYNC | winsound.SND_NODEFAULT
                winsound.PlaySound(str(wav), flags)
                return
        except RuntimeError:
            pass
        try:
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        except RuntimeError:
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
