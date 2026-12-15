# Trợ lý học tập thông minh

Ứng dụng desktop trên Windows giúp học sinh lớp 9 giữ tư thế đúng, không ngủ gật, không bỏ bàn học và quản lý thời gian học bằng Pomodoro. Mọi lời nhắc đều bằng **giọng nói tiếng Việt** thân thiện.

## Cấu trúc

```text
AI-help-study/
├── src/
│   ├── main.py          # điểm chạy
│   ├── ui_app.py        # giao diện
│   ├── vision.py        # nhận diện nhắm mắt, ngồi sát, rời bàn
│   └── audio.py         # phát giọng nhắc nhở
├── assets/
│   ├── sounds/          # các file giọng nói .mp3 có sẵn
│   └── models/face_landmarker.task   # mô hình MediaPipe
├── tools/generate_voices.py          # tạo lại file giọng nói
└── requirements.txt
```

## Cài đặt và chạy

```powershell
cd "C:\Users\hunte\OneDrive\Desktop\AI-help-study"
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\main.py
```

## Sử dụng

1. Chọn thời lượng: 25, 40, 50 phút hoặc **Tự chọn**.
2. Bấm **▶ Bắt đầu học** và ngồi đối diện camera.
3. Bấm **♪ Nghe thử** để kiểm tra loa.

Giọng nhắc chỉ phát khi đang trong **giờ học** và đồng hồ đang chạy:

| Tình huống | Điều kiện | Lời nhắc |
|---|---|---|
| Buồn ngủ | Nhắm mắt liên tục 2 giây | “Ơi, hình như bạn đang buồn ngủ rồi…” |
| Ngồi quá sát | Mặt chiếm > 38% bề ngang khung hình trong 4 giây | “Bạn đang ngồi sát màn hình quá đấy…” |
| Rời bàn học | Không thấy mặt trong 10 giây | “Bạn ơi, quay lại bàn học nào!” |
| Quay lại | Thấy mặt trở lại sau khi đã nhắc | “Chào mừng bạn quay lại!” |
| Hết giờ học / nghỉ | Theo Pomodoro | Nhắc nghỉ ngơi / học tiếp |

## Căn chỉnh nhận diện

Các ngưỡng nằm ở đầu [src/vision.py](src/vision.py) (`BLINK_THRESHOLD`, `DROWSY_SECONDS`, `CLOSE_FACE_RATIO`, `AWAY_SECONDS`...).
Chạy chế độ kiểm tra để xem thông số trực tiếp trên hình:

```powershell
.\.venv\Scripts\python.exe src\vision.py
```

## Đổi câu nhắc / giọng đọc

Sửa `MESSAGES` hoặc `VOICE` trong [tools/generate_voices.py](tools/generate_voices.py), rồi chạy (cần Internet):

```powershell
.\.venv\Scripts\python.exe -m pip install edge-tts
.\.venv\Scripts\python.exe tools\generate_voices.py --force
```

## Đóng gói EXE

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed --name TroLyHocTapThongMinh --collect-all mediapipe --collect-all customtkinter --add-data "assets;assets" src\main.py
```
