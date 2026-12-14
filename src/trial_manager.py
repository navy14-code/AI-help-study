"""Quản lý 3 ngày dùng thử và mã kích hoạt của StudyGuard Lite.

Ngày dùng thử lần đầu được ghi vào file JSON, rồi mã hóa base64.
Đây không phải mật mã mạnh: mục đích là chặn sửa tay bằng Notepad.
File hỏng (sửa dở base64) được coi là hết hạn, không tạo lại 3 ngày mới.
Xóa cả file thì máy tính đó được tính là lần cài đầu — đủ để demo bài thi.
"""

from __future__ import annotations

import base64
import ctypes
import json
import math
import os
from datetime import datetime, timedelta
from pathlib import Path


# Hai mã mẫu để ban giám khảo và nhóm kích hoạt trên sân khấu.
VALID_LICENSE_KEYS = (
    "SG9-VIP-2026",
    "STUDY-PRO-999",
)

TRIAL_DAYS = 3
_FILE_ATTRIBUTE_HIDDEN = 0x02
_FILE_ATTRIBUTE_READONLY = 0x01
_FILE_ATTRIBUTE_NORMAL = 0x80
_INVALID_FILE_ATTRIBUTES = 0xFFFFFFFF


class TrialManager:
    """Đọc/ghi hạn dùng thử và mở khóa khi mã nằm trong danh sách mẫu."""

    def __init__(self, config_path: str | Path | None = None) -> None:
        if config_path is None:
            base = Path(os.environ.get("APPDATA", str(Path.home())))
            folder = base / "StudyGuardLite"
            folder.mkdir(parents=True, exist_ok=True)
            config_path = folder / "trial.cfg"
        self.config_path = Path(config_path)
        self.config_path.parent.mkdir(parents=True, exist_ok=True)

    def check_status(self) -> dict:
        """Trả về hạn dùng hiện tại.

        is_active: còn ngày dùng thử hoặc đã có mã hợp lệ.
        days_left: số ngày thử còn lại (làm tròn lên). Bản quyền rồi vẫn trả số này.
        is_licensed: True khi mã đã lưu nằm trong danh sách mẫu.
        """
        data = self._load()
        is_licensed = self._is_valid_key(data.get("license_key", ""))
        days_left, in_trial = self._trial_remaining(data.get("first_run", ""))
        return {
            "is_active": in_trial or is_licensed,
            "days_left": days_left,
            "is_licensed": is_licensed,
        }

    def activate_license(self, key: str) -> bool:
        """Lưu mã nếu khớp danh sách mẫu. Trả về False khi mã sai hoặc rỗng."""
        if not isinstance(key, str):
            return False
        canonical = self._canonical_key(key)
        if canonical is None:
            return False

        data = self._load()
        # File đã bị sửa hỏng: không cho ghi đè để "cứu" hạn dùng.
        if data.get("_tampered"):
            data = {
                "first_run": "2000-01-01T00:00:00",
                "license_key": canonical,
                "activated_at": self._now_text(),
            }
        else:
            data["license_key"] = canonical
            data["activated_at"] = self._now_text()
        self._write(data)
        return True

    def _trial_remaining(self, first_run_text: str) -> tuple[int, bool]:
        """Đổi mốc thời gian kích hoạt thành (số ngày còn, còn trong hạn hay không)."""
        try:
            first_run = datetime.fromisoformat(first_run_text)
        except (TypeError, ValueError):
            return 0, False

        now = datetime.now().replace(microsecond=0)
        # Ngày trong file ở tương lai nghĩa là đồng hồ hoặc file đã bị kéo dài hạn.
        if first_run > now:
            first_run = now

        remaining = timedelta(days=TRIAL_DAYS) - (now - first_run)
        if remaining.total_seconds() <= 0:
            return 0, False
        days_left = math.ceil(remaining.total_seconds() / 86400)
        return days_left, True

    def _load(self) -> dict:
        """Đọc file cấu hình. Chưa có file thì tạo mốc dùng thử ngay lúc này."""
        if not self.config_path.exists():
            data = self._fresh_trial()
            self._write(data)
            return data

        try:
            encoded = self.config_path.read_bytes().strip()
            payload = base64.b64decode(encoded, validate=True)
            raw = json.loads(payload.decode("utf-8"))
            if not isinstance(raw, dict) or "first_run" not in raw:
                raise ValueError("Thiếu ngày kích hoạt")
            datetime.fromisoformat(str(raw["first_run"]))
        except (ValueError, json.JSONDecodeError, UnicodeError, OSError):
            # Giữ file hỏng nguyên trạng. Bộ nhớ chỉ coi như đã hết hạn.
            return {
                "first_run": "2000-01-01T00:00:00",
                "license_key": "",
                "activated_at": "",
                "_tampered": True,
            }

        raw.setdefault("license_key", "")
        raw.setdefault("activated_at", "")
        self._clamp_future_start(raw)
        return raw

    def _clamp_future_start(self, data: dict) -> None:
        """Nếu ngày bắt đầu lớn hơn giờ máy, kéo về hiện tại và ghi lại."""
        try:
            first_run = datetime.fromisoformat(str(data["first_run"]))
        except (TypeError, ValueError):
            return
        now = datetime.now().replace(microsecond=0)
        if first_run > now:
            data["first_run"] = now.isoformat()
            self._write(data)

    def _fresh_trial(self) -> dict:
        return {
            "first_run": self._now_text(),
            "license_key": "",
            "activated_at": "",
        }

    def _write(self, data: dict) -> None:
        """Ghi JSON dạng base64 và đặt thuộc tính file ẩn trên Windows."""
        public = {
            "first_run": data.get("first_run", self._now_text()),
            "license_key": data.get("license_key", ""),
            "activated_at": data.get("activated_at", ""),
        }
        encoded = base64.b64encode(
            json.dumps(public, ensure_ascii=False).encode("utf-8")
        )
        # Python không ghi đè được file đang mang cờ Hidden trên Windows.
        self._unhide_file(self.config_path)
        self.config_path.write_bytes(encoded)
        self._hide_file(self.config_path)

    def _unhide_file(self, path: Path) -> None:
        """Bỏ cờ ẩn và chỉ-đọc trước khi ghi lại file cấu hình."""
        if os.name != "nt" or not path.exists():
            return
        try:
            get_attrs = ctypes.windll.kernel32.GetFileAttributesW
            set_attrs = ctypes.windll.kernel32.SetFileAttributesW
            get_attrs.restype = ctypes.c_uint32
            get_attrs.argtypes = [ctypes.c_wchar_p]
            set_attrs.argtypes = [ctypes.c_wchar_p, ctypes.c_uint32]
            attrs = get_attrs(str(path))
            if attrs == _INVALID_FILE_ATTRIBUTES:
                return
            cleared = attrs & ~(_FILE_ATTRIBUTE_HIDDEN | _FILE_ATTRIBUTE_READONLY)
            if cleared == 0:
                cleared = _FILE_ATTRIBUTE_NORMAL
            set_attrs(str(path), cleared)
        except OSError:
            pass

    def _hide_file(self, path: Path) -> None:
        """Đặt cờ Hidden của Windows. Thư mục AppData vẫn mở được khi bật hiện file ẩn."""
        if os.name != "nt":
            return
        try:
            ctypes.windll.kernel32.SetFileAttributesW(str(path), _FILE_ATTRIBUTE_HIDDEN)
        except OSError:
            pass

    def _is_valid_key(self, key: object) -> bool:
        return self._canonical_key(key) is not None

    def _canonical_key(self, key: object) -> str | None:
        if not isinstance(key, str):
            return None
        normalized = key.strip().upper()
        if not normalized:
            return None
        for item in VALID_LICENSE_KEYS:
            if item.upper() == normalized:
                return item
        return None

    def _now_text(self) -> str:
        return datetime.now().replace(microsecond=0).isoformat()


if __name__ == "__main__":
    manager = TrialManager()
    print("File cấu hình:", manager.config_path)
    print(manager.check_status())
