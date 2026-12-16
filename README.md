<p align="center">
  <img src="docs/banner.svg" alt="WaveCast — Lossless Wireless Phone Microphone & Speaker for Windows" width="100%" />
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Platform-Windows%2010%2F11-0078D6?style=flat-square&logo=windows&logoColor=white" alt="Windows" />
  <img src="https://img.shields.io/badge/Clients-iOS%20Safari%20%7C%20Android%20Chrome-188038?style=flat-square" alt="Mobile Browsers" />
  <img src="https://img.shields.io/badge/Audio-Float32%20%7C%20Bluetooth%20ADPCM-1a73e8?style=flat-square" alt="Float32 & ADPCM" />
  <img src="https://img.shields.io/badge/Transport-Wi--Fi%20%7C%20Bluetooth%20PAN%20%7C%20Cloudflare-f38020?style=flat-square" alt="Wi-Fi, Bluetooth PAN, Cloudflare" />
  <img src="https://img.shields.io/badge/Release-Standalone%20.exe-16a34a?style=flat-square" alt="Standalone EXE" />
</p>

**WaveCast** *(Phone Audio Bridge)* biến bất kỳ điện thoại **iPhone hoặc Android** nào thành **micro và loa không dây** cho máy tính Windows — **không cần cài ứng dụng trên điện thoại**, chạy bằng **1 tệp `.exe` độc lập trên Windows** (không cần cài Python hay thư viện bổ sung).

- **Trên Wi-Fi / USB**: truyền **IEEE 32-bit Float PCM nguyên bản 100%** (Stereo 2 kênh 48 kHz cho loa, Mono gốc cho micro).
- **Trên Bluetooth (PAN) / Internet**: tự động chuyển sang **IMA-ADPCM 48 kHz Stereo** (`0.58 Mbps`, nhẹ hơn **8 lần**), chạy mượt ngay cả khi không có router Wi-Fi.

> **Tải nhanh bản chạy ngay**: vào mục **[Releases](https://github.com/toan704/WaveCast/releases/latest)**, tải **`PhoneAudioBridge.exe`** và bấm đúp là dùng ngay.

---

## Kiến trúc hệ thống

<p align="center">
  <img src="docs/architecture.svg" alt="WaveCast Architecture Diagram" width="100%" />
</p>

### Luồng điều khiển Micro theo nhu cầu (`mic_on_demand`)

```mermaid
sequenceDiagram
    participant App as Meet / Zalo / Teams
    participant PC as WaveCast PC (bridge_core.py)
    participant Phone as Trình duyệt điện thoại (index.html)

    Phone->>PC: WSS /ws {"mic":true,"speaker":true,"rate":48000,"fmt":"f32","spk_ch":2}
    PC-->>Phone: audioSession = "playback" (ưu tiên loa ngoài)
    App->>PC: Bắt đầu thu từ CABLE Output
    PC->>Phone: {"cmd":"mic","on":true}
    Phone->>PC: Luồng Float32 PCM liên tục (20 ms/gói, không cắt VAD)
    PC->>App: MicSink Ring Buffer → WASAPI 120ms → CABLE Input
    App-->>PC: Dừng thu âm (sau 8 giây không ai dùng)
    PC->>Phone: {"cmd":"mic","on":false}
    Phone-->>Phone: Tắt track micro & trả audioSession về "playback"
```

---

## Thông số kỹ thuật & Chất lượng âm thanh

| Hạng mục | Chiều Loa (PC → Điện thoại) | Chiều Micro (Điện thoại → PC) |
| :--- | :--- | :--- |
| **Định dạng âm thanh** | **Wi-Fi/USB**: IEEE 32-bit Float Stereo (`3.07 Mbps`)<br>**Bluetooth/4G**: IMA-ADPCM 48 kHz Stereo (`0.38 Mbps`) | **Wi-Fi/USB**: IEEE 32-bit Float Mono (`1.54 Mbps`)<br>**Bluetooth/4G**: IMA-ADPCM 48 kHz Mono (`0.19 Mbps`) |
| **Tần số lấy mẫu** | Đồng bộ theo `AudioContext` (mặc định **48 kHz**) | Đồng bộ theo `AudioContext` (mặc định **48 kHz**) |
| **Xử lý tín hiệu** | Nguyên bản 100% từ WASAPI Loopback | Tắt AEC / NS / AGC & VAD → giữ 100% âm gốc, tránh nhầm loa trong |
| **Bộ đệm WASAPI** | `120 ms` + tách luồng gửi `asyncio.Queue(12)` | `120 ms` + `MicSink` Ring Buffer (`60 ms` prebuffer, `10 ms`/nhịp) |
| **Chống giật & trôi xung** | Prebuffer `80 ms`, tự bù `±0.2%` nội suy tuyến tính | Prebuffer `60 ms`, tự bù `±0.2%` nội suy tuyến tính |
| **Chống tiếng tách (Click)** | Crossfade `128 mẫu` khi dồn gói + fade-out `0.95ⁿ` | Crossfade `128 mẫu` + fade-in/fade-out `128 mẫu` |
| **Định tuyến loa điện thoại** | `audioSession = "playback"` (luôn phát **loa ngoài**) | Tự trả về `"playback"` khi tắt micro, `"auto"` khi dừng |
| **Băng thông trung bình** | `3.07 Mbps` (Wi-Fi) / **`0.38 Mbps` (Bluetooth)** | `1.54 Mbps` (Wi-Fi) / **`0.19 Mbps` (Bluetooth)** |

---

## Thang đo & Chỉ số đo thực tế

<p align="center">
  <img src="docs/metrics.svg" alt="WaveCast Benchmarks and Scales" width="100%" />
</p>

| Chỉ số kiểm chứng | Trước tối ưu | Sau tối ưu (WaveCast v2) | Mục tiêu / Ngưỡng chuẩn |
| :--- | :---: | :---: | :---: |
| **Timer Windows (`winmm`)** | `15.6 ms` | **`1.0 ms`** | `≤ 2.0 ms` |
| **Đệm WASAPI (thu & phát)** | `10–20 ms` | **`120 ms`** | `≥ 80 ms` |
| **Biên độ nhảy khi crossfade** | `0.35 – 1.00` *(kêu rẹc)* | **`0.0576`** *(sóng sin 440 Hz)* | Khớp đạo hàm sóng (`0 click`) |
| **Độ chính xác DSP ổn định** | Nén 16-bit + gộp Mono | **`100% Bit-Exact Float32`** | Không suy hao lượng tử |
| **Phản hồi giao diện (Mobile/PC)** | — | **`13 ms`** | `≤ 120 ms` |
| **Cổng kiểm chất lượng UI** | — | **`24/24 đạt` • `0 lỗi lint`** | 100% xanh |

---

## Chế độ kết nối & Cổng mạng

| Chế độ | Cổng / Giao thức | Phạm vi | Ghi chú bảo mật & cài đặt |
| :--- | :--- | :--- | :--- |
| **Wi-Fi nội bộ (LAN)** | `HTTPS / WSS :55580` | Cùng mạng Wi-Fi | Tự tạo chứng chỉ ECDSA SECP256R1; chế độ mặc định **Nguyên bản 32-bit** |
| **Bluetooth (PAN)** | `HTTPS / WSS :55580` | Không cần Wi-Fi | Ghép đôi + bật Chia sẻ kết nối Bluetooth; tự dò IP & tự nén nhẹ **0.58 Mbps** |
| **USB Tethering** | `HTTPS / WSS :55580` | Cắm cáp trực tiếp | Tự dò card mạng USB, giữ **100% Float32 nguyên bản**, trễ cực thấp |
| **Cloudflare Link nhanh** | Origin `127.0.0.1:55582` | Internet (4G/5G/Wi-Fi) | Tạo link `https://*.trycloudflare.com` tức thì, không cần tài khoản |
| **Cloudflare Tên miền riêng** | Origin `127.0.0.1:55582` | Internet cố định | Dán token tunnel & tên miền trong tab **Internet** |
| **IP công khai** | `TCP :55580` | Internet trực tiếp | Mở cổng `55580` trên router về IP máy tính |
| **Bảng điều khiển PC** | `HTTP 127.0.0.1:55581` | **Chỉ máy cục bộ** | Chặn mọi truy cập ngoài qua middleware `local_only` |

---

## Cài đặt & Sử dụng nhanh

### 1. Cài micro ảo (chỉ 1 lần trên Windows)
1. Tải miễn phí **[VB-Audio Virtual Cable](https://vb-audio.com/Cable/)**.
2. Giải nén, chuột phải `VBCABLE_Setup_x64.exe` → **Run as administrator** → **Install Driver**.
3. **Khởi động lại máy tính**, sau đó chọn micro **`CABLE Output (VB-Audio Virtual Cable)`** trong Meet, Zalo, Teams, Discord...

### 2. Chạy WaveCast trên Windows
- Mở `dist\PhoneAudioBridge.exe` (ứng dụng mở cửa sổ WebView2 riêng; đóng cửa sổ sẽ thu gọn xuống khay hệ thống).
- Lần đầu Windows Firewall hỏi → chọn **Allow** *(Private networks)*.
- Hoặc chạy trực tiếp từ Python:
  ```powershell
  pip install -r requirements.txt
  python agent.py
  ```

### 3. Kết nối trên điện thoại
1. Quét mã QR trên bảng điều khiển bằng Camera điện thoại (hoặc mở link hiển thị).
2. Chọn **Micro** và/hoặc **Loa**, bấm **Bắt đầu** và cấp quyền micro.

---

## Build từ mã nguồn & Kiểm thử

```powershell
# Build tệp thực thi duy nhất dist\PhoneAudioBridge.exe (tự tải công cụ vào .buildtools)
.\build.bat
```

```powershell
# Kiểm tra luật thiết kế & đo giao diện bằng Playwright
python .aipro/lint.py .
python .aipro/sweep.py
python .aipro/sweep.py --config .aipro/sweep-phone.json
```

---

## Cấu trúc dự án

| Đường dẫn | Vai trò |
| :--- | :--- |
| `agent.py` | Điểm khởi chạy ứng dụng Windows (WebView2, khay hệ thống `pystray`, single-instance) |
| `bridge_core.py` | Lõi âm thanh WASAPI, `MicSink` ring buffer, `PhoneSession`, máy chủ HTTPS/WSS & API cục bộ |
| `remote.py` | Quản lý Cloudflare Tunnel, phát hiện IP công khai, khởi động cùng Windows (`HKCU Run`) |
| `web/index.html` | Trang khách cho điện thoại (`AudioWorklet` Stereo Player & Raw Float32 Capture) |
| `web/console.html` | Bảng điều khiển cục bộ trên PC (QR, thiết bị âm thanh, gain, tab Internet, nhật ký) |
| `web/tokens.css`, `states.css`, `kit.css`, `kit.js` | Hệ thống giao diện thống nhất (phong cách Google Material, font Roboto đóng gói sẵn) |
| `build.bat`, `build_windows.ps1` | Script tự động đóng gói `dist\PhoneAudioBridge.exe` bằng PyInstaller |
| `docs/` | Ảnh vector minh họa (`banner.svg`, `architecture.svg`, `metrics.svg`) cho tài liệu |
| `DECISIONS.md`, `REGRESSIONS.md` | Sổ quyết định thiết kế và sổ theo dõi lớp lỗi hồi quy |
