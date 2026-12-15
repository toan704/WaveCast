# Phone Audio Bridge: điện thoại làm micro và loa cho máy tính

Bộ gồm 3 phần dùng chung một giao diện (chuẩn AI Pro Design):
- **PhoneAudioBridge.exe**: chương trình chạy trên máy tính Windows.
- **PhoneAudioBridge.apk**: ứng dụng cho điện thoại Android (Wi-Fi hoặc cáp USB).
- **Trang web cho iPhone**: chương trình trên máy tính tự tạo link và mã QR, mở bằng Safari là dùng được, không cần cài gì.

## 1. Chuẩn bị máy tính (một lần)
1. Cài **VB-Audio Virtual Cable** (miễn phí) tại https://vb-audio.com/Cable/, sau đó **khởi động lại máy**. Đây là "micro ảo" để Meet, Zalo, Teams nhận tiếng từ điện thoại. Chương trình có sẵn nút "Tải VB-Cable".
2. Mở `PhoneAudioBridge.exe`. Lần đầu Windows Firewall hỏi thì chọn **Allow** (mạng Private).
3. Trong Meet, Zalo, Teams chọn micro **CABLE Output (VB-Audio Virtual Cable)**.

## 2. Android qua Wi-Fi
1. Cài `PhoneAudioBridge.apk` lên điện thoại (cho phép cài ứng dụng không rõ nguồn gốc).
2. Trên máy tính chọn tab **Android Wi-Fi**.
3. Trên điện thoại chọn **Wi-Fi**, bấm **Tìm** để tự thấy máy tính, rồi bấm **Bắt đầu**.

## 3. Android qua cáp USB
1. Bật **Tùy chọn nhà phát triển** (bấm 7 lần vào "Số hiệu bản tạo"), rồi bật **Gỡ lỗi USB**.
2. Trên máy tính chọn tab **Android USB** và cắm cáp. Trên điện thoại chọn **Cho phép**.
3. Trong ứng dụng chọn **USB**, rồi bấm **Bắt đầu**.

## 4. iPhone (qua web)
1. Trên máy tính chọn tab **iPhone Web**, dùng Camera của iPhone quét mã QR.
2. Lần đầu Safari báo "kết nối không riêng tư". Đây là chứng chỉ tự tạo của máy bạn: chọn **Hiển thị chi tiết**, rồi **Truy cập trang web này**.
3. Chọn Micro và/hoặc Loa, bấm **Bắt đầu**, cho phép dùng micro.
4. Giữ trang mở và màn hình sáng. iPhone khóa màn hình sẽ tạm dừng âm thanh.

## Xử lý sự cố
- **Người nghe bị vọng tiếng**: cắm tai nghe vào điện thoại hoặc giảm âm lượng loa điện thoại.
- **Nghe tiếng ở cả máy tính lẫn điện thoại**: giảm âm lượng bằng nút trên màn hình hoặc loa máy tính.
- **Micro nhỏ**: kéo thanh "Độ lớn micro" trong chương trình.
- **Không tìm thấy máy tính**: kiểm tra hai máy cùng Wi-Fi, chương trình đang mở, Firewall đã cho phép. Hoặc gõ IP hiển thị trên máy tính.

## Build lại từ mã nguồn
Bấm đúp `build.bat`. Script tự tải Python, JDK, Android SDK, Gradle vào thư mục `.buildtools` (không cần quyền admin), rồi tạo `dist\PhoneAudioBridge.exe` và `dist\PhoneAudioBridge.apk`. Có thể dùng GitHub Actions (`.github/workflows/build-apk.yml`) để build trên mạng.
