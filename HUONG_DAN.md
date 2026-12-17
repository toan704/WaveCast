# Phone Audio Bridge (bản web)

Biến điện thoại (iPhone hoặc Android) thành micro và loa không dây cho máy tính Windows. Điện thoại chỉ cần mở một link, không phải cài ứng dụng.

## Cài một lần trên máy tính
1. Cài **VB-Audio Virtual Cable** (miễn phí) tại https://vb-audio.com/Cable/: giải nén, chuột phải `VBCABLE_Setup_x64.exe`, chọn **Run as administrator**, rồi **Install Driver**. Sau đó **khởi động lại máy**.
2. Mở `PhoneAudioBridge.exe`. Chương trình chạy nền ở khay hệ thống (góc phải thanh tác vụ) và tự mở **bảng điều khiển** trong trình duyệt (http://127.0.0.1:55581). Lần đầu Windows Firewall hỏi thì chọn **Allow** (mạng Private).
3. Trong Meet, Zalo, Teams hãy chọn micro **CABLE Output (VB-Audio Virtual Cable)**.

## Dùng trên điện thoại
1. Điện thoại và máy tính dùng chung một mạng Wi-Fi.
2. Quét mã QR trên bảng điều khiển bằng camera điện thoại, hoặc mở link hiển thị bên cạnh.
3. Lần đầu trình duyệt báo "kết nối không riêng tư": đây là chứng chỉ tự tạo của máy bạn. Chọn **Hiển thị chi tiết**, rồi **Truy cập trang web này**.
4. Chọn Micro và/hoặc Loa, bấm **Bắt đầu**, rồi cho phép dùng micro.

## Ứng dụng và chạy nền
- Đóng cửa sổ thì chương trình vẫn chạy ở khay hệ thống; bấm biểu tượng ở khay để mở lại, chọn Thoát để tắt hẳn.
- Bật **Khởi động cùng Windows** trong tab Cài đặt: chương trình tự chạy ẩn mỗi khi bật máy.

## Dùng qua Internet
- **Cloudflare, Link nhanh**: bấm là có link https dạng trycloudflare.com (đổi mỗi lần bật), không cần tài khoản.
- **Cloudflare, Tên miền riêng**: tạo tunnel trong Cloudflare Zero Trust, thêm Public Hostname trỏ tới `http://localhost:55582`, rồi dán token và tên miền vào tab Internet.
- **IP công khai**: mở cổng 55580 (TCP) trên router về máy này.
- Không có mã bảo vệ: ai có link đều dùng được micro và loa. Tắt Internet khi không dùng.

## Loa ngoài Media 100% & tự bật Micro thông minh (giữ 60 giây)
- Khi bấm **Bắt đầu**, điện thoại chạy thuần chế độ **Loa ngoài Media 100%** (không nhảy sang Âm lượng cuộc gọi).
- Khi có ứng dụng trên PC mở micro (Meet, Zalo, Discord, Ghi âm...), điện thoại tự bật micro và **giữ mở suốt phiên + thêm 60 giây sau khi nói xong** để không bị ngắt giữa chừng; hết 60 giây rảnh sẽ tự trả lại loa ngoài Media 100% (hoặc chạm tắt nút **Micro** để trả về loa ngoài ngay lập tức).
- Trạng thái được nhớ sẵn trong trình duyệt để khi F5 tự kết nối lại. Trên **iPhone Safari**, để không bao giờ bị hỏi lại quyền Micro khi F5 hoặc tự bật mic, chỉnh 1 lần duy nhất: chạm biểu tượng bên trái thanh địa chỉ (`AA` / cài đặt trang) → **Cài đặt trang web** → **Micro** → **Cho phép** → tải lại trang (mở trực tiếp trong Safari, không dùng shortcut Màn hình chính).

## Xử lý sự cố
- **Bảng điều khiển báo chưa cài VB-Cable**: cài theo bước 1 rồi khởi động lại máy.
- **Điện thoại không mở được link**: kiểm tra cùng Wi-Fi, chương trình đang chạy, Firewall đã cho phép.
- **Người nghe bị vọng tiếng**: đeo tai nghe vào điện thoại hoặc giảm âm lượng loa điện thoại.
- **Micro nhỏ**: tăng "Độ lớn micro" trong tab Cài đặt.
- **iPhone khóa màn hình làm ngắt âm thanh**: giữ trang mở khi cần dùng liên tục.

## Build lại
Bấm đúp `build.bat`. Script dùng Python có sẵn trên máy (hoặc tự tải), cài thư viện vào `.buildtools` và tạo `dist\PhoneAudioBridge.exe`.

## Dành cho người phát triển
Dự án dùng AI Pro Design: đọc `CLAUDE.md`, `DECISIONS.md`, `REGRESSIONS.md` trước khi sửa giao diện. Cổng kiểm: `python3 .aipro/lint.py .`, `python3 .aipro/sweep.py` (bảng điều khiển) và `python3 .aipro/sweep.py --config .aipro/sweep-phone.json` (trang điện thoại). Đội agent ở `.claude/agents/` (ai-pro-design và ECC).
