# Trợ lý học tập thông minh

Ứng dụng desktop trên Windows giúp học sinh duy trì tư thế, phát hiện buồn ngủ và quản lý thời gian học bằng Pomodoro.

## Cấu trúc

```text
Trợ lý học tập thông minh/
├── src/
│   ├── main.py
│   ├── vision.py
│   └── ui_app.py
├── requirements.txt
└── StudyGuardLite.spec
```

## Yêu cầu

- Windows 10/11
- Webcam
- Loa hoặc tai nghe
- Python 3.11 64-bit

## Cài đặt

```powershell
cd D:\Desktop\StudyGuardLite\StudyGuardLite
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\main.py
```

## Sử dụng

1. Cho phép Windows truy cập webcam.
2. Nhập thời gian học và thời gian nghỉ bằng phút.
3. Bấm **Áp dụng thời gian**.
4. Bấm **Bắt đầu phiên học AI**.
5. Giữ khuôn mặt trong khung hình.

Ngoài mặc định 25 phút học và 5 phút nghỉ, thời gian có thể đặt:

- Học: từ 1 đến 180 phút
- Nghỉ: từ 1 đến 60 phút

## Nhận diện

- EAR dưới `0.21` trong `2.5 giây`: phát hiện buồn ngủ.
- Khuôn mặt rộng trên `38%` khung hình trong `5 giây`: phát hiện ngồi quá sát.
- Khi phát hiện trạng thái không an toàn trong pha học, ứng dụng đọc cảnh báo bằng giọng nói.
- Cảnh báo từ nhận diện được giới hạn tối đa một lần mỗi 8 giây.

Ngưỡng có thể điều chỉnh ở đầu [src/vision.py](/D:/Desktop/StudyGuardLite/StudyGuardLite/src/vision.py).

## Công nghệ

- CustomTkinter
- OpenCV
- MediaPipe
- Pillow
- pyttsx3
- PyInstaller

## Đóng gói EXE

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed --name TroLyHocTapThongMinh --collect-all mediapipe --collect-all customtkinter src\main.py
```
