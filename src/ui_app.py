"""Giao diện Trợ lý học tập thông minh, thiết kế thân thiện cho học sinh lớp 9.

Giao diện sinh động với cấp độ tập trung (XP), mục tiêu ngôi sao và lời nhắc
bằng giọng nói tiếng Việt. Camera chạy ở luồng riêng; Tkinter chỉ việc vẽ.
"""

from __future__ import annotations

import ctypes
import os
import random
import threading
import time
from datetime import datetime

# Đặt DPI trước khi Tkinter tạo cửa sổ, nếu không chữ bị mờ trên Windows.
if os.name == "nt":
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except (AttributeError, OSError):
            pass

import cv2
import customtkinter as ctk
from PIL import Image, ImageDraw

# Các gói thời gian có sẵn: tên hiển thị -> (phút học, phút nghỉ)
PRESETS = {
    "25 phút": (25, 5),
    "40 phút": (40, 10),
    "50 phút": (50, 10),
    "Tự chọn": None,
}
DEFAULT_PRESET = "25 phút"

# Khoảng cách tối thiểu giữa các lần nhắc cùng loại (giây)
ALERT_COOLDOWN = {"away": 20.0, "drowsy": 10.0, "too_close": 15.0}
ALERT_MIN_GAP = 5.0  # khoảng cách tối thiểu giữa hai câu nhắc bất kỳ

VIDEO_SIZE = (600, 450)
DAILY_STAR_GOAL = 3

# ---- Bảng màu tươi sáng, nổi khối ----
BG = "#EDF2FF"
CARD = "#FFFFFF"
CARD_BORDER = "#D9E2F5"
TEXT = "#1B254B"
MUTED = "#64748B"
PRIMARY = "#5B6CFF"
PRIMARY_HOVER = "#4757E6"

# Mốc danh hiệu theo điểm tập trung (XP)
LEVELS = [
    (0, "Tân binh chăm chỉ", "#DCE3FF", "#4757E6"),
    (50, "Ong thợ tập trung", "#E6F7EE", "#167A4A"),
    (150, "Chiến thần lớp 9", "#FFF3E0", "#C05600"),
    (300, "Học bá siêu đẳng", "#F3E8FF", "#7B3FC4"),
]

STUDY_TIPS = [
    "Quy tắc 20-20-20: cứ 20 phút học, nhìn ra xa 6 mét trong 20 giây cho mắt thật khỏe nhé!",
    "Giữ lưng thẳng, mắt cách màn hình khoảng một cánh tay để tránh mỏi cổ và cận thị.",
    "Chuẩn bị sẵn một cốc nước bên bàn học — uống từng ngụm nhỏ giúp não tỉnh táo hơn hẳn!",
    "Chia bài ôn thi lớp 9 thành từng phần nhỏ 25 phút sẽ dễ nhớ và đỡ ngán hơn học dồn.",
    "Mỗi phiên hoàn thành là thêm một ngôi sao sáng. Cố lên nào, mục tiêu hôm nay là 3 sao!",
]

# Mỗi trạng thái: (biểu tượng, tiêu đề, lời khuyên, nền, màu chữ, màu viền)
STATUS_STYLES = {
    "ready": ("★", "Sẵn sàng rồi!", "Bấm “Bắt đầu học” khi bạn đã sẵn sàng nhé.", "#EEF1FF", "#3D4ED8", "#C7D2FE"),
    "focused": ("☺", "Tập trung cực đỉnh!", "Phong độ rất tốt! Tiếp tục giữ vững nhé.", "#E6F9EF", "#147A4B", "#A7F3D0"),
    "drowsy": ("☾", "Ơ, buồn ngủ rồi à?", "Mở mắt ra, hít thở thật sâu hoặc uống ngụm nước nhé.", "#FFE8EE", "#C2264B", "#FECDD3"),
    "too_close": ("⚠", "Ngồi xa một chút nhé", "Ngả lưng ra sau, giữ khoảng cách một cánh tay với màn hình.", "#FFF2E2", "#B85C00", "#FED7AA"),
    "no_face": ("?", "Mình chưa thấy bạn", "Ngồi vào giữa khung hình, nhìn về phía màn hình nhé.", "#F1F5F9", "#475569", "#CBD5E1"),
    "away": ("✋", "Bạn đi đâu rồi?", "Quay lại bàn học nhanh nhé, bài học đang chờ bạn!", "#F4EAFF", "#7B3FC4", "#DDD6FE"),
    "break": ("☕", "Giờ nghỉ thư giãn", "Đứng dậy vươn vai, uống nước và nhìn ra xa một chút nhé.", "#E6F4FF", "#1565C0", "#BAE6FD"),
    "paused": ("❚❚", "Đang tạm dừng", "Bấm “Học tiếp” khi bạn quay lại bàn học nhé.", "#F1F5F9", "#475569", "#CBD5E1"),
    "error": ("✖", "Chưa mở được camera", "", "#FDECEC", "#9B2C2C", "#FECACA"),
}


class StudyGuardApp(ctk.CTk):
    """Cửa sổ chính: camera, trạng thái, đồng hồ học và điểm tập trung."""

    def __init__(self, vision_analyzer, voice_player) -> None:
        super().__init__()
        self.vision = vision_analyzer
        self.voice = voice_player

        ctk.set_appearance_mode("light")
        ctk.set_default_color_theme("blue")

        self.title("Trợ lý học tập thông minh")
        self.configure(fg_color=BG)
        self.minsize(1100, 720)
        self.geometry("1120x745")

        # ---- luồng camera ----
        self._alive = True
        self._lock = threading.Lock()
        self._latest = {"frame": None, "state": None, "error": None, "seq": 0}
        self._shown_seq = -1
        self._photo = None
        self._thread: threading.Thread | None = None

        # ---- đồng hồ học ----
        self.phase = "study"
        self.study_seconds, self.break_seconds = (m * 60 for m in PRESETS[DEFAULT_PRESET])
        self.remaining = self.study_seconds
        self.timer_running = False
        self.session_started = False
        self._phase_deadline = time.monotonic() + self.remaining
        self._last_tick = time.monotonic()

        # ---- thống kê, XP & nhắc nhở ----
        self.sessions_done = 0
        self.focus_seconds = 0.0
        self.xp = 0
        self._xp_buffer = 0.0
        self.reminders = 0
        self._last_alert_at: dict[str, float] = {}
        self._last_any_alert = 0.0
        self._away_alerted = False
        self._status_key = None
        self._presets_visible = True
        self._tip_index = 0

        self._fonts = {
            "title": ctk.CTkFont(family="Segoe UI", size=24, weight="bold"),
            "subtitle": ctk.CTkFont(family="Segoe UI", size=13),
            "section": ctk.CTkFont(family="Segoe UI", size=15, weight="bold"),
            "body": ctk.CTkFont(family="Segoe UI", size=14),
            "small": ctk.CTkFont(family="Segoe UI", size=12),
            "badge": ctk.CTkFont(family="Segoe UI", size=13, weight="bold"),
            "icon": ctk.CTkFont(family="Segoe UI Symbol", size=38),
            "status": ctk.CTkFont(family="Segoe UI", size=19, weight="bold"),
            "timer": ctk.CTkFont(family="Segoe UI", size=54, weight="bold"),
            "button": ctk.CTkFont(family="Segoe UI", size=16, weight="bold"),
            "stat": ctk.CTkFont(family="Segoe UI", size=24, weight="bold"),
        }

        self._build_layout()
        self._show_status("no_face")
        self._update_timer_view()
        self._update_level_badge()

        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self._thread = threading.Thread(target=self._camera_loop, name="studyguard-camera", daemon=True)
        self._thread.start()
        self.after(50, self._poll_camera)
        self.after(200, self._tick)

    # ================================================================ giao diện
    def _card(self, parent, **kwargs) -> ctk.CTkFrame:
        kwargs.setdefault("fg_color", CARD)
        kwargs.setdefault("corner_radius", 18)
        kwargs.setdefault("border_width", 1)
        kwargs.setdefault("border_color", CARD_BORDER)
        return ctk.CTkFrame(parent, **kwargs)

    def _build_layout(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_columnconfigure(1, weight=0, minsize=395)
        self.grid_rowconfigure(1, weight=1)

        self._build_header()

        left = ctk.CTkFrame(self, fg_color="transparent")
        left.grid(row=1, column=0, sticky="nsew", padx=(20, 10), pady=(4, 18))
        self._build_camera(left)
        self._build_stats(left)

        right = ctk.CTkFrame(self, fg_color="transparent")
        right.grid(row=1, column=1, sticky="nsew", padx=(10, 20), pady=(4, 18))
        self._build_status(right)
        self._build_timer(right)
        self._build_presets(right)
        self._build_study_tip(right)

    def _build_header(self) -> None:
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=20, pady=(14, 6))
        header.grid_columnconfigure(0, weight=1)

        brand = ctk.CTkFrame(header, fg_color="transparent")
        brand.grid(row=0, column=0, sticky="w")

        self._bot_icon = self._create_bot_icon()
        ctk.CTkLabel(brand, text="", image=self._bot_icon).pack(side="left", padx=(0, 12))

        titles = ctk.CTkFrame(brand, fg_color="transparent")
        titles.pack(side="left")
        ctk.CTkLabel(titles, text="StudyBot · Bạn đồng hành lớp 9", font=self._fonts["title"], text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(titles, text=self._greeting(), font=self._fonts["subtitle"], text_color=MUTED).pack(anchor="w")

        controls = ctk.CTkFrame(header, fg_color="transparent")
        controls.grid(row=0, column=1, sticky="e")

        self.level_pill = ctk.CTkLabel(
            controls,
            text="",
            font=self._fonts["badge"],
            corner_radius=14,
            height=42,
            padx=14,
        )
        self.level_pill.pack(side="left", padx=(0, 10))

        sound = self._card(controls, corner_radius=14)
        sound.pack(side="left")
        self.voice_switch = ctk.CTkSwitch(
            sound,
            text="Giọng nhắc",
            font=self._fonts["body"],
            text_color=TEXT,
            progress_color=PRIMARY,
            command=self._on_toggle_voice,
        )
        self.voice_switch.select()
        self.voice_switch.pack(side="left", padx=(12, 8), pady=8)
        ctk.CTkButton(
            sound,
            text="♪ Nghe thử",
            width=92,
            height=30,
            corner_radius=10,
            font=self._fonts["small"],
            fg_color="#EEF1FF",
            hover_color="#DDE3FF",
            text_color=PRIMARY,
            command=lambda: self.voice.play("test", force=True),
        ).pack(side="left", padx=(0, 10), pady=8)

    @staticmethod
    def _create_bot_icon(size: int = 48) -> ctk.CTkImage:
        """Vẽ biểu tượng robot nhỏ (StudyBot) sắc nét cho phần tiêu đề."""
        scale = 3
        s = size * scale
        img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)

        # Nền bo góc xanh tím
        d.rounded_rectangle((4, 18, s - 4, s - 4), radius=34, fill="#5B6CFF")
        # Ăng-ten trên đầu
        cx = s // 2
        d.line((cx, 20, cx, 8), fill="#4757E6", width=8)
        d.ellipse((cx - 10, 0, cx + 10, 20), fill="#34D399")
        # Tai hai bên
        d.rounded_rectangle((0, 58, 12, 98), radius=6, fill="#4757E6")
        d.rounded_rectangle((s - 12, 58, s, 98), radius=6, fill="#4757E6")
        # Mặt kính robot
        d.rounded_rectangle((22, 42, s - 22, s - 24), radius=22, fill="#1E293B")
        # Hai mắt sáng + miệng cười
        d.ellipse((38, 62, 58, 82), fill="#38BDF8")
        d.ellipse((s - 58, 62, s - 38, 82), fill="#38BDF8")
        d.arc((54, 78, s - 54, 102), start=15, end=165, fill="#34D399", width=6)

        img = img.resize((size, size), Image.Resampling.LANCZOS)
        return ctk.CTkImage(light_image=img, dark_image=img, size=(size, size))

    @staticmethod
    def _greeting() -> str:
        hour = datetime.now().hour
        if hour < 11:
            part = "Chào buổi sáng"
        elif hour < 14:
            part = "Chào buổi trưa"
        elif hour < 18:
            part = "Chào buổi chiều"
        else:
            part = "Chào buổi tối"
        return f"{part}! Mình là StudyBot — cùng bạn tập trung và về đích nhé."

    def _build_camera(self, parent) -> None:
        card = self._card(parent, border_width=2, border_color="#CFD9F2")
        card.pack(fill="x")
        self.video_label = ctk.CTkLabel(
            card,
            text="Đang mở camera...",
            width=VIDEO_SIZE[0],
            height=VIDEO_SIZE[1],
            fg_color="#E8EDF5",
            corner_radius=14,
            font=self._fonts["body"],
            text_color=MUTED,
            wraplength=420,
        )
        self.video_label.pack(padx=10, pady=10)

    def _build_stats(self, parent) -> None:
        row = ctk.CTkFrame(parent, fg_color="transparent")
        row.pack(fill="x", pady=(12, 0))
        row.grid_columnconfigure((0, 1, 2), weight=1, uniform="stat")

        self.stat_sessions, self.stat_stars = self._stat_card(
            row, 0, "Phiên học hôm nay", "#4F46E5", "#F5F7FF", "#C7D2FE", extra="☆☆☆"
        )
        self.stat_minutes, self.stat_xp = self._stat_card(
            row, 1, "Phút đã tập trung", "#0D9488", "#F0FDFA", "#99F6E4", extra="⚡ 0 XP"
        )
        self.stat_reminders, _ = self._stat_card(
            row, 2, "Lần được nhắc nhở", "#EA580C", "#FFF7ED", "#FED7AA"
        )

    def _stat_card(
        self, parent, column: int, caption: str, color: str, bg: str, border: str, extra: str = ""
    ) -> tuple[ctk.CTkLabel, ctk.CTkLabel | None]:
        card = self._card(parent, fg_color=bg, border_color=border)
        card.grid(row=0, column=column, sticky="ew", padx=(0 if column == 0 else 6, 0 if column == 2 else 6))
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=14, pady=(10, 0))
        value = ctk.CTkLabel(top, text="0", font=self._fonts["stat"], text_color=color)
        value.pack(side="left")
        extra_label = None
        if extra:
            extra_label = ctk.CTkLabel(top, text=extra, font=self._fonts["small"], text_color=color)
            extra_label.pack(side="right", pady=(4, 0))
        ctk.CTkLabel(card, text=caption, font=self._fonts["small"], text_color=MUTED).pack(
            anchor="w", padx=14, pady=(0, 10)
        )
        return value, extra_label

    def _build_status(self, parent) -> None:
        self.status_card = ctk.CTkFrame(parent, corner_radius=18, fg_color="#F1F5F9", border_width=2, border_color="#CBD5E1")
        self.status_card.pack(fill="x")
        self.status_card.grid_columnconfigure(1, weight=1)
        self.status_icon = ctk.CTkLabel(self.status_card, text="", font=self._fonts["icon"], width=62)
        self.status_icon.grid(row=0, column=0, rowspan=2, padx=(14, 8), pady=14)
        self.status_title = ctk.CTkLabel(
            self.status_card, text="", font=self._fonts["status"], anchor="w", justify="left", wraplength=275
        )
        self.status_title.grid(row=0, column=1, sticky="sw", padx=(0, 14), pady=(16, 0))
        self.status_tip = ctk.CTkLabel(
            self.status_card, text="", font=self._fonts["small"], anchor="w", justify="left", wraplength=275
        )
        self.status_tip.grid(row=1, column=1, sticky="nw", padx=(0, 14), pady=(2, 16))

    def _build_timer(self, parent) -> None:
        card = self._card(parent)
        card.pack(fill="x", pady=(12, 0))

        self.phase_chip = ctk.CTkLabel(
            card, text="", font=self._fonts["small"], corner_radius=10, height=28, width=120
        )
        self.phase_chip.pack(pady=(16, 0))
        self.timer_label = ctk.CTkLabel(card, text="25:00", font=self._fonts["timer"], text_color=TEXT)
        self.timer_label.pack(pady=(0, 2))
        self.progress = ctk.CTkProgressBar(card, height=10, corner_radius=5, progress_color=PRIMARY, fg_color="#E8EDF5")
        self.progress.set(0)
        self.progress.pack(fill="x", padx=24, pady=(0, 10))

        plan_row = ctk.CTkFrame(card, fg_color="transparent")
        plan_row.pack(fill="x", padx=24, pady=(0, 12))
        self.plan_label = ctk.CTkLabel(plan_row, text="", font=self._fonts["small"], text_color=MUTED)
        self.plan_label.pack(side="left")
        self.btn_change_plan = ctk.CTkButton(
            plan_row,
            text="✕ Đóng",
            width=112,
            height=28,
            corner_radius=8,
            font=self._fonts["small"],
            fg_color="#EEF1FF",
            hover_color="#DDE3FF",
            text_color=PRIMARY,
            command=self._toggle_presets,
        )
        self.btn_change_plan.pack(side="right")

        buttons = ctk.CTkFrame(card, fg_color="transparent")
        buttons.pack(fill="x", padx=20, pady=(0, 16))
        buttons.grid_columnconfigure(0, weight=3)
        buttons.grid_columnconfigure(1, weight=1)
        self.btn_start = ctk.CTkButton(
            buttons,
            text="▶  Bắt đầu học",
            height=48,
            corner_radius=14,
            font=self._fonts["button"],
            fg_color="#22A06B",
            hover_color="#1B8A5B",
            command=self._on_start_pause,
        )
        self.btn_start.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        ctk.CTkButton(
            buttons,
            text="↺  Làm lại",
            height=48,
            corner_radius=14,
            font=self._fonts["body"],
            fg_color="#EEF1F6",
            hover_color="#DFE4EC",
            text_color=TEXT,
            command=self._on_reset,
        ).grid(row=0, column=1, sticky="ew")

    def _build_presets(self, parent) -> None:
        self.presets_card = self._card(parent)
        self.presets_card.pack(fill="x", pady=(12, 0))
        header = ctk.CTkFrame(self.presets_card, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(12, 6))
        ctk.CTkLabel(header, text="Chọn thời gian phiên học", font=self._fonts["section"], text_color=TEXT).pack(
            side="left"
        )
        ctk.CTkButton(
            header,
            text="Thu gọn",
            width=68,
            height=26,
            corner_radius=8,
            font=self._fonts["small"],
            fg_color="#EEF1F6",
            hover_color="#DFE4EC",
            text_color=MUTED,
            command=self._hide_presets,
        ).pack(side="right")

        self.preset_buttons = ctk.CTkSegmentedButton(
            self.presets_card,
            values=list(PRESETS),
            height=36,
            font=self._fonts["small"],
            fg_color="#EEF1F6",
            unselected_color="#EEF1F6",
            unselected_hover_color="#DFE4EC",
            selected_color=PRIMARY,
            selected_hover_color=PRIMARY_HOVER,
            text_color=TEXT,
            text_color_disabled=MUTED,
            command=self._on_preset,
        )
        self.preset_buttons.set(DEFAULT_PRESET)
        self.preset_buttons.pack(fill="x", padx=18)

        self.preset_hint = ctk.CTkLabel(self.presets_card, text="", font=self._fonts["small"], text_color=MUTED)
        self.preset_hint.pack(anchor="w", padx=18, pady=(6, 12))

        self.custom_row = ctk.CTkFrame(self.presets_card, fg_color="transparent")
        ctk.CTkLabel(self.custom_row, text="Học", font=self._fonts["small"], text_color=TEXT).pack(side="left")
        self.study_entry = ctk.CTkEntry(self.custom_row, width=56, height=32, justify="center")
        self.study_entry.insert(0, "30")
        self.study_entry.pack(side="left", padx=(6, 4))
        ctk.CTkLabel(self.custom_row, text="phút   Nghỉ", font=self._fonts["small"], text_color=TEXT).pack(side="left")
        self.break_entry = ctk.CTkEntry(self.custom_row, width=56, height=32, justify="center")
        self.break_entry.insert(0, "5")
        self.break_entry.pack(side="left", padx=(6, 4))
        ctk.CTkLabel(self.custom_row, text="phút", font=self._fonts["small"], text_color=TEXT).pack(side="left")
        ctk.CTkButton(
            self.custom_row,
            text="Lưu",
            width=60,
            height=32,
            corner_radius=10,
            fg_color=PRIMARY,
            hover_color=PRIMARY_HOVER,
            command=self._apply_custom,
        ).pack(side="right")
        self._update_preset_hint()

    def _build_study_tip(self, parent) -> None:
        self.tip_card = self._card(parent, fg_color="#FFFDF5", border_color="#FDE68A")
        header = ctk.CTkFrame(self.tip_card, fg_color="transparent")
        header.pack(fill="x", padx=18, pady=(12, 4))
        ctk.CTkLabel(header, text="★  Góc tiếp sức lớp 9", font=self._fonts["section"], text_color="#B45309").pack(
            side="left"
        )
        ctk.CTkButton(
            header,
            text="↻ Mẹo khác",
            width=80,
            height=26,
            corner_radius=8,
            font=self._fonts["small"],
            fg_color="#FEF3C7",
            hover_color="#FDE68A",
            text_color="#92400E",
            command=self._next_tip,
        ).pack(side="right")
        self.tip_label = ctk.CTkLabel(
            self.tip_card,
            text=STUDY_TIPS[0],
            font=self._fonts["small"],
            text_color="#78350F",
            wraplength=340,
            justify="left",
        )
        self.tip_label.pack(anchor="w", padx=18, pady=(0, 14))

    def _next_tip(self) -> None:
        choices = [i for i in range(len(STUDY_TIPS)) if i != self._tip_index]
        self._tip_index = random.choice(choices) if choices else 0
        self.tip_label.configure(text=STUDY_TIPS[self._tip_index])

    # ============================================================ trạng thái
    def _show_status(self, key: str, tip: str | None = None) -> None:
        if key == self._status_key and tip is None:
            return
        self._status_key = key
        icon, title, default_tip, background, color, border = STATUS_STYLES[key]
        self.status_card.configure(fg_color=background, border_color=border)
        self.status_icon.configure(text=icon, text_color=color)
        self.status_title.configure(text=title, text_color=color)
        self.status_tip.configure(text=tip if tip is not None else default_tip, text_color=color)

    def _status_from_state(self, state: dict) -> str:
        if self.timer_running and self.phase == "break":
            return "break"
        if not state["face_detected"]:
            return "away" if state["is_away"] and self.session_started else "no_face"
        if state["is_drowsy"]:
            return "drowsy"
        if state["is_too_close"]:
            return "too_close"
        if not self.session_started:
            return "ready"
        if not self.timer_running:
            return "paused"
        return "focused"

    # ============================================================ đồng hồ học
    def _on_start_pause(self) -> None:
        if self.timer_running:
            self.remaining = max(0, int(round(self._phase_deadline - time.monotonic())))
            self.timer_running = False
        else:
            if self.remaining <= 0:
                self.remaining = self._phase_total()
            self._phase_deadline = time.monotonic() + self.remaining
            self._last_tick = time.monotonic()
            self.timer_running = True
            if not self.session_started:
                self.session_started = True
                if self.phase == "study":
                    self.voice.play("start")
            self._hide_presets()
        self._status_key = None
        self._update_timer_view()

    def _on_reset(self) -> None:
        self.timer_running = False
        self.session_started = False
        self.phase = "study"
        self.remaining = self.study_seconds
        self._phase_deadline = time.monotonic() + self.remaining
        self._away_alerted = False
        self._status_key = None
        self._update_timer_view()

    def _show_presets(self) -> None:
        if self._presets_visible:
            return
        self._presets_visible = True
        self.tip_card.pack_forget()
        self.presets_card.pack(fill="x", pady=(12, 0))
        self.btn_change_plan.configure(text="✕ Đóng")

    def _hide_presets(self) -> None:
        if not self._presets_visible:
            return
        self._presets_visible = False
        self.presets_card.pack_forget()
        self.tip_card.pack(fill="x", pady=(12, 0))
        self.btn_change_plan.configure(text="✎ Đổi thời gian")

    def _toggle_presets(self) -> None:
        if self._presets_visible:
            self._hide_presets()
        else:
            self._show_presets()

    def _on_preset(self, name: str) -> None:
        minutes = PRESETS[name]
        if minutes is None:
            self.custom_row.pack(fill="x", padx=18, pady=(0, 14))
            self.preset_hint.configure(text="Nhập số phút rồi bấm Lưu (học 5–120, nghỉ 1–30).", text_color=MUTED)
            return
        self.custom_row.pack_forget()
        self._set_durations(*minutes)
        self._hide_presets()

    def _apply_custom(self) -> None:
        try:
            study = int(self.study_entry.get().strip())
            rest = int(self.break_entry.get().strip())
        except ValueError:
            self.preset_hint.configure(text="Bạn hãy nhập số phút bằng chữ số nhé.", text_color="#C2264B")
            return
        if not (5 <= study <= 120 and 1 <= rest <= 30):
            self.preset_hint.configure(text="Học từ 5 đến 120 phút, nghỉ từ 1 đến 30 phút nhé.", text_color="#C2264B")
            return
        self._set_durations(study, rest)
        self._hide_presets()

    def _set_durations(self, study_minutes: int, break_minutes: int) -> None:
        self.study_seconds = study_minutes * 60
        self.break_seconds = break_minutes * 60
        self._on_reset()
        self._update_preset_hint()

    def _update_preset_hint(self) -> None:
        text = f"Học {self.study_seconds // 60} phút · Nghỉ {self.break_seconds // 60} phút"
        self.preset_hint.configure(text=text, text_color=MUTED)
        self.plan_label.configure(text=text)

    def _phase_total(self) -> int:
        return self.study_seconds if self.phase == "study" else self.break_seconds

    def _tick(self) -> None:
        """Cập nhật đồng hồ và điểm tập trung theo thời gian thật."""
        if not self._alive:
            return
        now = time.monotonic()
        if self.timer_running:
            if self.phase == "study":
                delta = now - self._last_tick
                self.focus_seconds += delta
                if self._status_key == "focused":
                    self._xp_buffer += delta
                    if self._xp_buffer >= 10.0:
                        earned = int(self._xp_buffer // 10.0) * 5
                        self._xp_buffer %= 10.0
                        self.xp += earned
            left = int(round(self._phase_deadline - now))
            if left <= 0:
                self._switch_phase()
            else:
                self.remaining = left
                self._update_timer_view()
        self._last_tick = now
        self._update_stats()
        self.after(200, self._tick)

    def _switch_phase(self) -> None:
        if self.phase == "study":
            self.sessions_done += 1
            self.xp += 50
            self.phase = "break"
            self.voice.play("break_start")
        else:
            self.phase = "study"
            self.voice.play("break_end")
        self.remaining = self._phase_total()
        self._phase_deadline = time.monotonic() + self.remaining
        self._away_alerted = False
        self._status_key = None
        self._next_tip()
        self._update_timer_view()

    def _update_timer_view(self) -> None:
        minutes, seconds = divmod(max(0, self.remaining), 60)
        self.timer_label.configure(text=f"{minutes:02d}:{seconds:02d}")
        total = self._phase_total()
        self.progress.set(1 - self.remaining / total if total else 0)

        if self.phase == "study":
            chip_text, chip_bg, chip_fg, bar = "✎  Giờ học", "#EEF1FF", PRIMARY, PRIMARY
        else:
            chip_text, chip_bg, chip_fg, bar = "☕  Giờ nghỉ", "#E3F2FD", "#1565C0", "#42A5F5"
        if not self.session_started:
            chip_text = "Chưa bắt đầu"
        elif not self.timer_running:
            chip_text = "Đang tạm dừng"
        self.phase_chip.configure(text=chip_text, fg_color=chip_bg, text_color=chip_fg)
        self.progress.configure(progress_color=bar)

        if self.timer_running:
            self.btn_start.configure(text="❚❚  Tạm dừng", fg_color="#F2A93B", hover_color="#DB9529")
        elif self.session_started:
            self.btn_start.configure(text="▶  Học tiếp", fg_color="#22A06B", hover_color="#1B8A5B")
        else:
            self.btn_start.configure(text="▶  Bắt đầu học", fg_color="#22A06B", hover_color="#1B8A5B")

    def _update_level_badge(self) -> None:
        level_num = 1
        title, bg, fg = LEVELS[0][1:]
        for idx, (threshold, name, badge_bg, badge_fg) in enumerate(LEVELS, start=1):
            if self.xp >= threshold:
                level_num = idx
                title, bg, fg = name, badge_bg, badge_fg
        self.level_pill.configure(text=f"★ Lv.{level_num} · {title}", fg_color=bg, text_color=fg)

    def _update_stats(self) -> None:
        self.stat_sessions.configure(text=str(self.sessions_done))
        stars = min(DAILY_STAR_GOAL, self.sessions_done)
        if self.stat_stars is not None:
            self.stat_stars.configure(text="★" * stars + "☆" * (DAILY_STAR_GOAL - stars))
        self.stat_minutes.configure(text=str(int(self.focus_seconds // 60)))
        if self.stat_xp is not None:
            self.stat_xp.configure(text=f"⚡ {self.xp} XP")
        self.stat_reminders.configure(text=str(self.reminders))
        self._update_level_badge()

    # ============================================================== nhắc nhở
    def _maybe_alert(self, state: dict) -> None:
        """Chỉ nhắc khi đang trong giờ học và đồng hồ đang chạy."""
        if not self.timer_running or self.phase != "study":
            return

        if state["face_detected"] and self._away_alerted:
            self._away_alerted = False
            self.voice.play("welcome_back")

        if state["is_away"]:
            key = "away"
        elif state["is_drowsy"]:
            key = "drowsy"
        elif state["is_too_close"]:
            key = "too_close"
        else:
            return

        now = time.monotonic()
        if now - self._last_any_alert < ALERT_MIN_GAP:
            return
        if now - self._last_alert_at.get(key, -1e9) < ALERT_COOLDOWN[key]:
            return
        self._last_alert_at[key] = now
        self._last_any_alert = now
        self.reminders += 1
        if key == "away":
            self._away_alerted = True
        self.voice.play(key)

    def _on_toggle_voice(self) -> None:
        self.voice.enabled = bool(self.voice_switch.get())

    # ================================================================ camera
    def _camera_loop(self) -> None:
        """Mở webcam và chạy nhận diện ngoài luồng giao diện."""
        if os.name == "nt":
            try:
                ctypes.windll.ole32.CoInitializeEx(None, 0x2)
            except OSError:
                pass

        capture = None
        try:
            capture = self._open_camera()
            if capture is None:
                self._publish(
                    error="Không tìm thấy camera. Hãy kiểm tra camera đã cắm chưa và cho phép ứng dụng dùng camera trong Cài đặt Windows.",
                    clear_frame=True,
                )
                return

            failures = 0
            while self._alive:
                ok, frame = capture.read()
                if not ok or frame is None:
                    failures += 1
                    if failures >= 15:
                        self._publish(error="Camera bị ngắt kết nối. Hãy kiểm tra lại dây cắm camera nhé.", clear_frame=True)
                    time.sleep(0.1)
                    continue
                failures = 0
                try:
                    annotated, state = self.vision.process_frame(frame)
                except Exception as exc:  # noqa: BLE001 - báo lỗi lên giao diện
                    self._publish(error=f"Có lỗi khi xử lý hình ảnh: {exc}", clear_frame=True)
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

    @staticmethod
    def _open_camera():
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
            frame = self._latest["frame"]
            state = None if self._latest["state"] is None else dict(self._latest["state"])

        if seq != self._shown_seq:
            self._shown_seq = seq
            if error and frame is None:
                self._photo = None
                self.video_label.configure(text=error, image="", fg_color="#FDECEC", text_color="#9B2C2C")
                self._show_status("error", tip=error)
            elif frame is not None:
                image = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
                self._photo = ctk.CTkImage(light_image=image, dark_image=image, size=VIDEO_SIZE)
                self.video_label.configure(image=self._photo, text="", fg_color="#E8EDF5")
            if state is not None:
                self._show_status(self._status_from_state(state))
                self._maybe_alert(state)

        self.after(40, self._poll_camera)

    def _on_close(self) -> None:
        """Dừng luồng camera rồi mới đóng cửa sổ, để đèn webcam tắt theo."""
        if not self._alive:
            return
        self._alive = False
        self.timer_running = False
        if self._thread is not None:
            self._thread.join(timeout=3.0)
        try:
            self.vision.close()
        except Exception:  # noqa: BLE001
            pass
        self.voice.close()
        self.destroy()


if __name__ == "__main__":
    print("Hay chay file chinh: python src/main.py")
