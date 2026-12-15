"""Phát các file giọng nói nhắc nhở có sẵn trong assets/sounds.

Dùng MCI có sẵn trong Windows (winmm.dll) để phát mp3, không cần cài thêm
thư viện. Âm thanh phát trên một luồng riêng, xếp hàng lần lượt để hai câu
nhắc không đọc chồng lên nhau.
"""

from __future__ import annotations

import ctypes
import itertools
import os
import queue
import random
import sys
import threading
from pathlib import Path


def resource_dir() -> Path:
    """Thư mục gốc chứa assets, chạy được cả khi đóng gói bằng PyInstaller."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent.parent


SOUNDS_DIR = resource_dir() / "assets" / "sounds"


class VoicePlayer:
    """Hàng đợi phát giọng nhắc. Gọi play("drowsy") để đọc một câu loại drowsy."""

    def __init__(self, sounds_dir: Path = SOUNDS_DIR) -> None:
        self.sounds_dir = sounds_dir
        self.enabled = True
        self._clips: dict[str, list[Path]] = {}
        self._last_clip: dict[str, Path] = {}
        self._queue: queue.Queue[Path | None] = queue.Queue(maxsize=3)
        self._alias_counter = itertools.count()
        self._load_clips()
        self._thread = threading.Thread(target=self._worker, name="studyguard-voice", daemon=True)
        self._thread.start()

    def _load_clips(self) -> None:
        if not self.sounds_dir.is_dir():
            return
        for path in sorted(self.sounds_dir.glob("*.mp3")):
            key = path.stem.rsplit("_", 1)[0]
            self._clips.setdefault(key, []).append(path)

    @property
    def available(self) -> bool:
        return bool(self._clips)

    def play(self, key: str, force: bool = False) -> None:
        """Xếp một câu nhắc vào hàng đợi. Hàng đợi đầy thì bỏ qua câu mới."""
        if not (self.enabled or force):
            return
        clips = self._clips.get(key)
        if not clips:
            self._beep()
            return
        # Không đọc lại đúng câu vừa đọc nếu còn câu khác cùng loại.
        choices = [clip for clip in clips if clip != self._last_clip.get(key)] or clips
        clip = random.choice(choices)
        self._last_clip[key] = clip
        try:
            self._queue.put_nowait(clip)
        except queue.Full:
            pass

    def close(self) -> None:
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass

    def _worker(self) -> None:
        while True:
            clip = self._queue.get()
            if clip is None:
                return
            if not self._play_file(clip):
                self._beep()

    def _play_file(self, path: Path) -> bool:
        if os.name != "nt":
            return False
        alias = f"sg{next(self._alias_counter)}"
        try:
            mci = ctypes.windll.winmm.mciSendStringW
            if mci(f'open "{path}" type mpegvideo alias {alias}', None, 0, None) != 0:
                return False
            try:
                return mci(f"play {alias} wait", None, 0, None) == 0
            finally:
                mci(f"close {alias}", None, 0, None)
        except OSError:
            return False

    @staticmethod
    def _beep() -> None:
        if os.name == "nt":
            try:
                import winsound

                winsound.MessageBeep(winsound.MB_ICONEXCLAMATION)
            except (ImportError, RuntimeError):
                pass
