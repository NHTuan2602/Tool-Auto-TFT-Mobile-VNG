# TFT Hybrid Tool (API + Multi-LDPlayer)

Tool tự động cày trận TFT Mobile VNG (`com.riotgames.league.teamfighttacticsvn`) trên **LDPlayer 9 / Android 14** kết hợp **ADB + OpenCV + Tesseract OCR + Riot Client API**.

## Tính năng chính
- **Đa giả lập (Multi-LDPlayer)**: Tự động quét ADB, gán cổng `mitmdump` riêng từng máy (`8080`, `8081`, ...), lưu session riêng theo từng thiết bị.
- **4 Chế độ chạy**:
  1. `1. Cay 1 tran -> Quay -> Out`: Cày 1 trận hợp lệ, tự quay Kho Báu bằng API và rời party.
  2. `2. Cay N tran -> Dung`: Tự đọc tiến độ **Nhiệm Vụ Tri Ân** (`X/20`) trực tiếp từ API Riot, chỉ cày đúng số trận còn thiếu; không tính trận nếu quá 15 phút hoặc chưa mua tướng/XP & đầu hàng.
  3. `3. Chi Quay Kho Bau (API)`: Tự liệt kê các banner đang mở, quay x10/x1 và phân loại vật phẩm hiếm ra `acc_trung.txt`.
  4. `4. Kiem tra Token & Vi (API)`: Kiểm tra số dư Treasure Tokens và tiến độ Tri Ân trên tất cả giả lập.
- **Nút `Quét Tri Ân & Chạy`**: Sau khi đổi tài khoản mới, bấm để làm mới token, đọc lại tiến độ Tri Ân và tự chạy tiếp nếu chưa đủ `20/20`.
- **Nút `Chế độ Đăng nhập`**: Tạm tắt Proxy (`:0`) để đăng nhập mượt, khi vào sảnh tự bật lại Proxy + mount lại CA cert.
- **Tự động xử lý popup & khôi phục**: Tự bấm `Đợi` khi gặp ANR, tự tắt popup cập nhật / `ĐÃ HIỂU`, tự khôi phục khi gặp `LỖI DỊCH VỤ ĐĂNG NHẬP`, tự nhận diện cửa hàng mở/đóng ở vòng `2-7+` để mua 5 ô tướng + mua XP + đầu hàng nhanh.

## Yêu cầu cấu hình LDPlayer
- **Độ phân giải**: `1280x720` (DPI `240`)
- **Root**: **Bật (Enable)** — cần để mount chứng chỉ `mitmproxy` hệ thống trên Android 14
- **ADB Debugging**: **Open Connection**

## Cài đặt & chạy từ mã nguồn
1. Cài Python 3.10+, [mitmproxy](https://mitmproxy.org/), và [Tesseract-OCR](https://github.com/UB-Mannheim/tesseract/wiki).
2. Cài thư viện Python:
   ```bash
   pip install -r requirements.txt
   ```
3. Chạy app:
   ```bash
   python tft_app.py
   ```

## Đóng gói bản Portable (mở là chạy)
```bash
python -m PyInstaller --noconfirm --onefile --windowed --name TFT_Hybrid_Tool tft_app.py
```
Khi chia sẻ bản `.exe`, đặt thư mục `img_data/` (và tùy chọn `adb/`, `mitmproxy/`, `tesseract/` nếu máy người dùng chưa cài sẵn) cùng thư mục với `TFT_Hybrid_Tool.exe`. Tool tự tạo chứng chỉ CA cục bộ từ `~/.mitmproxy` trên từng máy, không dùng chung cert cá nhân.
