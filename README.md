# StudyGuard Lite v1.0

Phần mềm desktop trên Windows giúp học sinh lớp 9 giữ khoảng cách với màn hình, phát hiện buồn ngủ qua webcam, và đếm giờ học – nghỉ theo Pomodoro. Bản này là gói cơ bản để demo trong 7 ngày (thi KHKT / Tin học trẻ).

## Cấu trúc thư mục

```text
StudyGuardLite/
├── src/
│   ├── main.py            # Chạy ứng dụng
│   ├── vision.py          # EAR, khoảng cách, Face Mesh
│   ├── trial_manager.py   # 3 ngày dùng thử + License Key
│   └── ui_app.py          # Giao diện CustomTkinter
├── assets/
│   └── alert.wav          # Tiếng cảnh báo ngắn
├── requirements.txt
└── README.md
```

## Yêu cầu

- Windows 10/11, webcam, loa hoặc tai nghe
- Python 3.11 (64-bit). MediaPipe 0.10.21 trong file yêu cầu chạy ổn trên bản này.

## Cài đặt và chạy thử

Mở PowerShell tại thư mục dự án:

```powershell
cd C:\Users\ADMIN\source\repos\StudyGuardLite
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe src\main.py
```

Nếu lệnh `py` không có, gọi thẳng trình thông dịch:

```powershell
& "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe" -m venv .venv
```

MediaPipe khai báo phụ thuộc `opencv-contrib-python`. Gói đó đè lên `opencv-python` và dễ làm hỏng `cv2`. Sau khi cài, gỡ bản contrib rồi cài lại đúng bản OpenCV trong `requirements.txt`:

```powershell
.\.venv\Scripts\python.exe -m pip uninstall -y opencv-contrib-python
.\.venv\Scripts\python.exe -m pip install --force-reinstall "opencv-python==4.10.0.84" "numpy>=1.26,<2"
```

Lần chạy đầu tiên tạo file hạn dùng thử. Từ lúc đó máy có **3 ngày**. Muốn buổi chấm vẫn hiện "còn 3 ngày", hãy xóa file cấu hình trước giờ lên sân khấu (cách xóa ở mục dưới).

### Quyền camera

Windows cần cho phép ứng dụng desktop dùng camera: **Cài đặt → Quyền riêng tư và bảo mật → Camera**. Nếu không có webcam, cửa sổ vẫn mở và báo *Không tìm thấy webcam* thay vì thoát đột ngột.

### Xem riêng phần nhận diện

```powershell
.\.venv\Scripts\python.exe src\vision.py
```

Nhấn `Q` trên cửa sổ hình để thoát. Dòng trạng thái bản quyền không nằm ở chế độ này.

```powershell
.\.venv\Scripts\python.exe src\trial_manager.py
```

In ra đường dẫn file cấu hình và trạng thái hiện tại.

## Cách dùng khi thuyết trình

1. Ngồi đối diện webcam, cách màn hình khoảng một cánh tay. Viền mặt màu xanh và nhãn **Đang tập trung**.
2. Nhắm mắt giữ hơn **2,5 giây**. EAR xuống dưới **0,21** thì nhãn chuyển **Phát hiện buồn ngủ** (đỏ).
3. Cúi sát webcam hơn **5 giây** sao cho mặt chiếm trên **38%** bề ngang khung hình. Nhãn chuyển **Cúi quá sát màn hình** (vàng).
4. Bấm **Bắt đầu phiên học AI**. Đồng hồ chạy 25 phút. Cảnh báo có tiếng, nhưng không quá **1 lần / 8 giây**, và chỉ kêu trong pha học (không kêu lúc nghỉ hoặc lúc tạm dừng).
5. Hết 25 phút, máy tự chuyển sang nghỉ 5 phút và kêu một tiếng. **Tạm dừng** giữ nguyên số phút. **Đặt lại** về 25:00.

Chữ trên khung hình là tiếng Anh (`FOCUSED`, `DROWSY`, `TOO CLOSE`) vì font của OpenCV không vẽ được dấu tiếng Việt. Nhãn đầy đủ nằm ở cột bên phải.

Ngưỡng nằm ở đầu `src/vision.py`: `EAR_THRESHOLD`, `DROWSY_SECONDS`, `CLOSE_FACE_RATIO`, `CLOSE_SECONDS`. Đổi số rồi chạy lại. Nếu máy thi hay báo nhầm buồn ngủ, thử nâng `EAR_THRESHOLD` từ `0.21` lên `0.24`.

## Bản quyền dùng thử

Thanh trên cùng hiện một trong ba câu:

- `Dùng thử miễn phí: còn X ngày`
- `Đã kích hoạt Gói Tháng`
- `Đã hết hạn dùng thử`

Hết hạn thì nút **Bắt đầu phiên học AI** bị khóa và popup nhập Key tự mở. Camera vẫn hiện để ban giám khảo thấy phần nhận diện.

File hạn dùng (ẩn) nằm tại:

```text
%APPDATA%\StudyGuardLite\trial.cfg
```

Nội dung là JSON, bọc base64 để sửa tay bằng Notepad không còn là ngày tháng đọc được. Đây không phải mã hóa mạnh. File base64 bị sửa gãy được coi là **hết hạn**, không được cộng lại 3 ngày. Xóa hẳn file thì lần mở sau được tính là ngày cài đầu.

Hiện file ẩn trong Explorer, hoặc bỏ cờ ẩn:

```powershell
attrib -h "$env:APPDATA\StudyGuardLite\trial.cfg"
```

### Test hết 3 ngày

Đóng ứng dụng trước. File cấu hình đang ẩn: bỏ cờ ẩn rồi mới ghi, nếu không Python báo Permission denied.

```powershell
$p = "$env:APPDATA\StudyGuardLite\trial.cfg"
attrib -h $p
.\.venv\Scripts\python.exe -c @"
import base64, json, os
from pathlib import Path
p = Path(os.environ['APPDATA']) / 'StudyGuardLite' / 'trial.cfg'
data = json.loads(base64.b64decode(p.read_bytes()))
data['first_run'] = '2020-01-01T00:00:00'
data['license_key'] = ''
data['activated_at'] = ''
p.write_bytes(base64.b64encode(json.dumps(data).encode('utf-8')))
print('Da ghi het han:', p)
"@
attrib +h $p
```

Mở lại ứng dụng: nút bắt đầu bị khóa, popup hiện ra. Nhập một mã bên dưới để mở khóa mà không cần sửa file.

### Reset về còn 3 ngày

```powershell
Remove-Item "$env:APPDATA\StudyGuardLite\trial.cfg" -Force
```

### Mã kích hoạt test

Cả hai mã đều mở **Gói Tháng** (dùng tiếp sau khi hết trial):

| Mã | Gói demo |
| --- | --- |
| `SG9-VIP-2026` | Gói Tháng |
| `STUDY-PRO-999` | Gói Tháng |

Gõ thường hay hoa đều được. Bảng giá trong popup là số mẫu: Gói Tháng **29.000đ**, Gói ôn thi 3 tháng **79.000đ**.

## Đóng gói một file exe

Chạy trong thư mục dự án, sau khi đã cài `requirements.txt`. Lần đóng gói đầu khá lâu vì MediaPipe kèm mô hình nhận diện.

```powershell
.\.venv\Scripts\pyinstaller.exe --noconfirm --clean --onefile --windowed --name StudyGuardLite --collect-all mediapipe --collect-all customtkinter --add-data "assets;assets" src\main.py
```

File bàn giao: `dist\StudyGuardLite.exe` (khoảng 220 MB). Lần đóng gói mất khoảng 2 phút. Giữa log có dòng `No module named 'torch'` — đó chỉ là cảnh báo phần AI thừa của MediaPipe, không phải lỗi. Chờ đến dòng `Building EXE from EXE-00.toc completed successfully`.

- `--onefile` gom thành một exe. `--windowed` tắt cửa sổ console.
- `--collect-all mediapipe` và `--collect-all customtkinter` kéo theo mô hình Face Mesh và theme giao diện. Thiếu hai cờ này, exe dễ lỗi ngay khi mở.
- `--add-data "assets;assets"` dùng dấu `;` trên Windows. File `alert.wav` được giải nén tạm lúc chạy.
- Exe mở chậm hơn chạy bằng Python (vài chục giây lần đầu) vì phải giải nén ra thư mục tạm.
- Một số phần mềm diệt virus gắn cờ nhầm với exe PyInstaller. Nên thử trên máy sạch trước ngày nộp.
- Máy nhận exe **không cần cài Python**. Vẫn cần webcam và quyền camera.
- Nếu exe báo thiếu DLL Visual C++, cài [Microsoft Visual C++ Redistributable 2015–2022 (x64)](https://learn.microsoft.com/en-us/cpp/windows/latest-supported-vc-redist).

Lỗi lúc chạy exe được ghi thêm tại `%APPDATA%\StudyGuardLite\error.log`.

## Xử lý sự cố thường gặp

**Cài thư viện báo xung đột OpenCV.** MediaPipe kéo theo `opencv-contrib-python`, trong khi dự án dùng `opencv-python`. Chỉ được giữ một bản. Cài đúng thứ tự:

```powershell
.\.venv\Scripts\python.exe -m pip uninstall -y opencv-python opencv-contrib-python
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip uninstall -y opencv-contrib-python
.\.venv\Scripts\python.exe -m pip install opencv-python==4.10.0.84
```

**Báo buồn ngủ khi mắt vẫn mở.** Tăng `EAR_THRESHOLD` trong `src/vision.py` (thử `0.24`). Ngồi gần đèn, không ngược sáng cửa sổ.

**Không báo khi đã cúi sát.** Giảm `CLOSE_FACE_RATIO` (thử `0.32`). Webcam góc rộng làm mặt trông nhỏ hơn.

**Không có tiếng.** Kiểm tra `assets\alert.wav` còn nằm cạnh thư mục `src`. Không có file thì chương trình dùng tiếng `MessageBeep` của Windows.
