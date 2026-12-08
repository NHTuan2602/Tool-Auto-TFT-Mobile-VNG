<div align="center">

# 🏆 TFT Hybrid Tool (API + Multi-LDPlayer)

**Tool tự động cày trận, săn Nhiệm Vụ Tri Ân (20 trận) & quay Kho Báu bằng Riot API cho Đấu Trường Chân Lý Mobile VNG**  
📌 **Phiên bản hiện tại hỗ trợ: Mùa 19 (Set 19 - Nhạc Hội Muôn Màu / Prismatic Tour)**

[![Tải Bản Chạy Ngay (Releases)](https://img.shields.io/badge/Download-Set19%20Portable%20(.zip)-brightgreen?style=for-the-badge)](https://github.com/NHTuan2602/Tool-Auto-TFT-Mobile-VNG/releases)

</div>

---

## ⚠️ LƯU Ý QUAN TRỌNG TRƯỚC KHI DÙNG

Đọc kỹ trước khi chạy để tránh lỗi đứng sảnh, không bắt được token hoặc không tính trận:

1. **Đúng mùa giải hỗ trợ**: Bản hiện tại thiết kế cho **TFT Mobile VNG Mùa 19 (`com.riotgames.league.teamfighttacticsvn`)**. Khi Riot/VNG cập nhật mùa mới hoặc đổi giao diện nút bấm lớn (CHƠI / ĐẤU THƯỜNG / Cài đặt...), có thể cần cập nhật lại ảnh mẫu trong `img_data/` hoặc tọa độ.
2. **Cấu hình LDPlayer 9 (Android 14) BẮT BUỘC**:
   - **Độ phân giải**: `1280 x 720` (DPI `240`) — sai độ phân giải tool sẽ bấm lệch tọa độ.
   - **Quyền Root**: **BẮT BUỘC BẬT (Enable)** trong Cài đặt LDPlayer -> *Khác / Other* -> *Quyền Root*. Tool cần quyền Root để tự mount chứng chỉ `mitmproxy` vào hệ thống Android 14 nhằm đọc token API.
   - **ADB Debugging**: Bật **Open Connection** (*Cài đặt -> Khác -> Gỡ lỗi ADB*).
   - **Tối ưu bộ nhớ (vMemUsage)**: Để ở mức **Mặc định (tắt giải phóng bộ nhớ mạnh)**, tắt hiển thị FPS. Nếu bật tối ưu bộ nhớ quá mức trên LD1, game sẽ phải nạp lại tài nguyên liên tục dẫn đến giật/ANR (*Đấu Trường Chân Lý không phản hồi*).
   - **CPU / RAM khuyến nghị**: Tối thiểu `3 Cores / 4096 MB RAM` mỗi tab giả lập để TFT không bị crash lúc load trận.
3. **Không giải nén vào thư mục có dấu tiếng Việt hoặc nằm sâu trong `Program Files`**: Nên đặt ở đường dẫn ngắn không dấu như `D:\TFT_Hybrid_Tool\` để tránh lỗi quyền ghi `sessions/` và `mitmdump`.
4. **Quy tắc tính trận của Riot & tool**:
   - Để trận được tính vào **Nhiệm Vụ Tri Ân (20 trận)**, tài khoản **không được AFK hoàn toàn**. Tool sẽ tự AFK đến vòng `2-7+`, tự mua 5 ô tướng, mua XP đến khi còn `< 4` vàng, chờ hết giao tranh (`30s`) rồi mới đầu hàng.
   - Nếu trận quá `15 phút` hoặc thoát sớm khi chưa kịp mua tướng/XP, tool **không cộng số trận** và sẽ tự đánh bù trận khác.
5. **Bảo mật & Chứng chỉ**:
   - Phiên bản công khai **không chứa bất kỳ dữ liệu tài khoản hay chứng chỉ cá nhân nào**.
   - Lần đầu chạy, `mitmdump` tự sinh chứng chỉ CA riêng trên chính máy của bạn tại `%USERPROFILE%\.mitmproxy` và tự cài vào LDPlayer.
6. **Không tắt ngang cửa sổ giả lập khi proxy đang bật**: Khi muốn dừng hẳn, bấm nút **Dừng** hoặc đóng tool bằng nút `X` để tool tự trả `http_proxy` về `:0` (nếu lỡ tắt đột ngột khiến giả lập mất mạng, mở lại tool bấm `Chế độ Đăng nhập: BẬT` để reset proxy).

---

## 📦 Cách cài đặt & chạy nhanh

### Cách 1: Tải bản Portable (khuyên dùng — mở là chạy, không cần cài Python/mitmproxy/Tesseract)
1. Vào mục **[Releases](https://github.com/NHTuan2602/Tool-Auto-TFT-Mobile-VNG/releases)** -> tải file `TFT_Hybrid_Tool_Set19_Portable.zip`.
2. Giải nén ra thư mục không dấu (ví dụ `D:\TFT_Hybrid_Tool\`).
3. Mở các giả lập LDPlayer trước, đăng nhập sẵn game (hoặc mở sẵn màn hình game).
4. Chạy **`TFT_Hybrid_Tool.exe`** (nên Run as Administrator nếu gặp lỗi ADB/Firewall).

### Cách 2: Chạy từ mã nguồn Python
1. Cài Python 3.10+, [mitmproxy](https://mitmproxy.org/), và [Tesseract-OCR](https://github.com/UB-Mannheim/tesseract/wiki).
2. Cài thư viện:
   ```bash
   pip install -r requirements.txt
   ```
3. Chạy:
   ```bash
   python tft_app.py
   ```

---

## 🎮 Hướng Dẫn Sử Dụng Chi Tiết

### Bước 1: Quét giả lập & Bắt Token
1. Mở LDPlayer đã vào game TFT, bấm **`Quét ADB`** trên tool -> danh sách máy (`emulator-5554, emulator-5556...`) sẽ tự hiện lên và tool tự bật `mitmdump` riêng cho từng máy (`8080`, `8081`...).
2. Nếu trên màn hình game báo **`LỖI DỊCH VỤ ĐĂNG NHẬP`** hoặc đăng nhập acc mới bị lỗi mạng:
   - Bấm **`Chế độ Đăng nhập: TẮT`** -> chuyển sang **`BẬT (Tắt Proxy)`** để đăng nhập bình thường.
   - Khi đã vào tới sảnh chính, bấm tắt nút đó đi (hoặc bấm thẳng **`Bắt đầu`**) để tool tự bật lại Proxy + cài lại Cert.
   - *(Ngoài ra khi đang chạy auto mà gặp nút `KẾT NỐI LẠI`, tool cũng tự chuyển sang chế độ đăng nhập, reset game và chờ tối đa 7 phút để tự khôi phục).*

### Bước 2: Chọn Chức năng & Chạy
| Chức năng | Công dụng |
| :--- | :--- |
| **`1. Cay 1 tran -> Quay -> Out`** | Đánh 1 trận hợp lệ -> tự quay hết Kho Báu bằng API -> tự rời party. |
| **`2. Cay N tran -> Dung`** | Tự đọc tiến độ **Nhiệm Vụ Tri Ân (`X/20`)** từ server Riot -> tự cày đúng số trận còn thiếu (VD đang `2/20` sẽ chạy thêm `18` trận) rồi theo dõi mỗi 10 phút. |
| **`5. Cay Pass den LV -> Dung`** | Tự đọc cấp **Battlepass (`kBattlepass`)** qua API Riot -> cày liên tục tới đúng mốc **LV Pass** đã nhập (mặc định `43`, có thể đổi sang `44`/`45`) rồi tự dừng. |
| **`3. Chi Quay Kho Bau (API)`** | Bấm **`Tải Banner`** để chọn banner muốn quay -> bấm **`Bắt đầu`** để quay x10/x1 siêu tốc không cần mở shop trên giả lập. |
| **`4. Kiem tra Token & Vi (API)`** | Kiểm tra nhanh số Treasure Tokens hiện có, tiến độ Tri Ân `X/20` và trạng thái trận trên tất cả giả lập. |

### Bước 3: Đổi acc mới khi cày xong
- Sau khi máy nào chạy xong `20/20` (hoặc bạn tự đổi sang acc khác vào tới sảnh):
- Bấm **`Quét Tri Ân & Chạy`**: tool tự xóa session cũ của các máy đang rảnh, chạm mở sảnh lấy token acc mới, đọc tiến độ Tri Ân từ API Riot — nếu `< 20` trận sẽ tự động chạy tiếp số trận còn thiếu (máy nào đang cày dở được giữ nguyên).

---

## 📁 File kết quả & Log
- `acc_trung.txt`: Tự động lưu tài khoản quay trúng vật phẩm hiếm (`Chibi`, `Hàng Hiệu`, `Tí Nị`, `Sân Đấu`, `Huy Chương Thần Thoại`...).
- `acc_da_lam.txt`: Lưu toàn bộ lịch sử quay Kho Báu.
- `tool_log.txt`: Toàn bộ log chạy theo thời gian thực để đối chiếu khi cần.
