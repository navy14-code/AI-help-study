"""Điểm chạy Trợ lý học tập thông minh: nối camera và giao diện.

Luồng webcam nằm trong ui_app.py. File này chỉ tạo các đối tượng và bắt lỗi
để máy không có camera, hoặc thiếu thư viện, không tắt ngang không lời nhắn.
"""

from __future__ import annotations

import ctypes
import os
import sys
import traceback
from datetime import datetime
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from audio import VoicePlayer
from ui_app import StudyGuardApp
from vision import StudyVisionAnalyzer


def _log_path() -> Path:
    base = Path(os.environ.get("APPDATA", str(Path.home())))
    folder = base / "StudyGuardLite"
    folder.mkdir(parents=True, exist_ok=True)
    return folder / "error.log"


def _report_error(exc: BaseException) -> None:
    """Ghi nhật ký và hiện hộp thoại. Bản exe không có cửa sổ console nên cần cả hai."""
    text = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    try:
        with _log_path().open("a", encoding="utf-8") as handle:
            handle.write(f"\n--- {datetime.now().isoformat(timespec='seconds')} ---\n")
            handle.write(text)
    except OSError:
        pass

    message = f"Không mở được Trợ lý học tập thông minh.\n\n{exc}\n\nChi tiết đã ghi tại:\n{_log_path()}"
    if os.name == "nt":
        ctypes.windll.user32.MessageBoxW(None, message, "Trợ lý học tập thông minh", 0x10)
    else:
        print(message, file=sys.stderr)


def main() -> None:
    print("Ung dung dang chay. Dong cua so de thoat.")
    try:
        vision = StudyVisionAnalyzer()
        voice = VoicePlayer()
        app = StudyGuardApp(vision, voice)
        app.mainloop()
    except Exception as exc:
        traceback.print_exc()
        _report_error(exc)
        sys.exit(1)


if __name__ == "__main__":
    main()
