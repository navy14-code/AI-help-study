"""Tạo sẵn các file giọng nói nhắc nhở (chạy một lần, cần Internet).

Dùng giọng đọc tiếng Việt tự nhiên của Microsoft (edge-tts). Ứng dụng chính
chỉ phát lại file .mp3 trong assets/sounds nên chạy được khi không có mạng.

Cách chạy:
    .\\.venv\\Scripts\\python.exe -m pip install edge-tts
    .\\.venv\\Scripts\\python.exe tools\\generate_voices.py

Muốn đổi câu nhắc: sửa MESSAGES bên dưới rồi chạy lại script với --force.
Tên file dạng <loại>_<số>.mp3; ứng dụng chọn ngẫu nhiên một file cùng loại
để lời nhắc đỡ lặp lại nhàm chán.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import edge_tts

# Giọng nữ miền Bắc, ấm và rõ, hợp để nhắc học sinh.
# Có thể đổi sang "vi-VN-NamMinhNeural" (giọng nam).
VOICE = "vi-VN-HoaiMyNeural"
RATE = "-5%"   # chậm hơn một chút cho dễ nghe
PITCH = "+2Hz"  # tươi hơn một chút

MESSAGES: dict[str, list[str]] = {
    "start": [
        "Bắt đầu giờ học rồi! Cố lên nhé, mình luôn ở đây cùng bạn.",
        "Mình cùng học thôi nào! Tập trung thật tốt nhé.",
    ],
    "drowsy": [
        "Ơi, hình như bạn đang buồn ngủ rồi. Mở mắt ra và hít thở thật sâu nào!",
        "Bạn ơi, đừng ngủ gật nhé! Rửa mặt hoặc uống chút nước cho tỉnh táo nào.",
        "Mắt bạn nhắm lâu quá rồi đấy. Ngồi thẳng lưng và tỉnh táo lại nhé!",
    ],
    "too_close": [
        "Bạn đang ngồi sát màn hình quá đấy. Lùi ra một chút để bảo vệ mắt nhé!",
        "Ngồi thẳng lưng lên nào! Giữ khoảng cách bằng một cánh tay với màn hình nhé.",
    ],
    "away": [
        "Bạn ơi, quay lại bàn học nào! Bài học đang chờ bạn đó.",
        "Bạn đi đâu rồi? Mau quay lại bàn học để học tiếp nhé!",
    ],
    "welcome_back": [
        "Chào mừng bạn quay lại! Mình cùng học tiếp nhé.",
    ],
    "break_start": [
        "Giỏi lắm! Hết giờ học rồi. Đứng dậy vươn vai, uống nước và cho mắt nghỉ ngơi nhé.",
    ],
    "break_end": [
        "Hết giờ nghỉ rồi. Quay lại bàn học và cùng tiếp tục nào!",
    ],
    "test": [
        "Xin chào! Âm thanh đang hoạt động tốt.",
    ],
}

OUT_DIR = Path(__file__).resolve().parent.parent / "assets" / "sounds"


async def _save(text: str, path: Path, attempts: int = 4) -> None:
    """Dịch vụ đôi khi ngắt kết nối; thử lại vài lần trước khi bỏ cuộc."""
    for attempt in range(1, attempts + 1):
        try:
            await edge_tts.Communicate(text, VOICE, rate=RATE, pitch=PITCH).save(str(path))
            return
        except Exception as exc:  # noqa: BLE001 - lỗi mạng đủ loại
            path.unlink(missing_ok=True)
            if attempt == attempts:
                raise
            print(f"  Lỗi ({exc.__class__.__name__}), thử lại lần {attempt + 1}...")
            await asyncio.sleep(2 * attempt)


async def _generate(force: bool) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for key, texts in MESSAGES.items():
        for index, text in enumerate(texts, start=1):
            path = OUT_DIR / f"{key}_{index}.mp3"
            if path.exists() and path.stat().st_size > 0 and not force:
                print(f"Bỏ qua {path.name} (đã có)")
                continue
            await _save(text, path)
            print(f"Đã tạo {path.name}: {text}")


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    # Thêm --force để tạo lại toàn bộ sau khi sửa câu nhắc.
    asyncio.run(_generate(force="--force" in sys.argv))
