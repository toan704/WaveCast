# DECISIONS: so quyet dinh cua chu du an

AI doc file nay dau moi phien. Moi quy tac chu du an chot duoc ghi mot dong, kem cach kiem tra tu dong. Khong xoa dong cu; muon doi thi them dong "THAY THE D-xx".

| ID | Quy tac | Ly do / ngay | Kiem tra tu dong |
|---|---|---|---|
| D-001 | Hover/focus/chạm không bao giờ có viền đen hoặc đỏ | chu du an ghet | lint: no-state-border-black-red; sweep: states |
| D-002 | Moi control cung chieu cao (token --h-ctrl) | nut Them lech o nhap | lint: no-hardcoded-control-height; sweep: heights |
| D-003 | Khong dung giao dien mac dinh cua trinh duyet (title, alert, picker) | dong bo phong cach toast | lint: no-native-title/dialog/picker |
| D-004 | Animation luon chay, ke ca khi he dieu hanh tat | chu du an yeu cau | lint: no-reduced-motion-opt-out |
| D-005 | Tab chuyen khong nay (bounce), 180ms | cam giac nang | lint: no-bounce-easing; sweep: timing |
| D-006 | Ve ngay tu du lieu co san, tai moi o nen | tre khi bam | sweep: timing |
| D-007 | Cung loai thanh phan phai dung chung hieu ung va component | sua mot noi, noi khac van sai | lint + kit |
| D-008 | San pham chi dung web: dien thoai (iPhone, Android) mo link; may tinh chay nen o khay he thong, moi thao tac o bang dieu khien web 127.0.0.1:55581. Bo APK, cua so tkinter, USB/adb | 2026-12-15, chu du an | cau truc du an |
| D-009 | Phong cach Google (Cloud console/Workspace): font Roboto dong goi kem, brand #1a73e8, chu #202124/#5f6368, vien #dadce0, nen #f8f9fa, bo control 4px, the 8px, control 36px PC/40px mobile | 2026-12-15, chu du an | tokens.css; sweep: heights |
| D-010 | Trang thai la chu co mau (ok/wait/error), khong cham trang thai, khong dau cham giua, khong thanh muc am | 2026-12-15, luat A2 | lint: no-middot; xem xet |
| D-011 | Bang dieu khien chi nghe 127.0.0.1 (HTTP); trang dien thoai HTTPS tu ky de trinh duyet cho dung micro | 2026-12-15 | code: local_only middleware |
| D-012 | Tiet kiem pin: 1 WebSocket moi dien thoai; micro chi bat khi co ung dung dang thu tu CABLE Output, tat sau 8 giay khong dung; loa chi gui khi may tinh phat tieng; dien thoai khong gui goi micro khi im lang (VAD); bo xu ly am thanh nghi sau 10 giay ranh; man hinh den sau 30 giay khong cham | 2026-12-15, chu du an | test_demand (lenh mic off 0s / on 4s / off 14s) |
| D-013 | Ung dung Windows: cua so rieng (WebView2), dong cua so = an xuong khay, `--hidden` khi khoi dong cung Windows (HKCU Run), bat/tat trong Cai dat | 2026-12-15, chu du an | code agent.py, remote.py |
| D-014 | Truy cap tu xa: Wi-Fi noi bo, Cloudflare (link nhanh trycloudflare hoac ten mien rieng bang token, origin http://localhost:55582), IP cong khai (mo cong 55580). Bang dieu khien luon chi 127.0.0.1 | 2026-12-15, chu du an | test cloudflared gia: link xuat hien, tat thi dung tien trinh |
| D-015 | KHONG dung ma truy cap trong link: chu du an chu dong bo, chap nhan ai co link deu ket noi duoc. Muon an toan thi tat Internet khi khong dung | 2026-12-15, chu du an | khong co |
| D-016 | THAY THE mot phan D-012: bo lop phu man hinh den "Dang chay / Cham de mo" tren trang dien thoai (khong can thiet vi tat man hinh van phat); khong bat che do goi thoai (`echoCancellation: true` / `play-and-record` khi khong dung mic) de tranh phat nho ra loa trong | 2026-12-15, chu du an | grep `saver`, `echoCancellation: true` trong web/ |
| D-017 | THAY THE mot phan D-012: am thanh nguyen ban 100% hai chieu: Float32 PCM stereo cho loa dien thoai, Float32 PCM lien tuc (khong cat VAD khi mic dang bat, khong xu ly thoai) cho micro; dung bo dem WASAPI 120ms + timer Windows 1ms + jitter buffer noi suy mem + fade-in/fade-out de khong rec rec | 2026-12-15, chu du an | unit test MicSink + encode_speaker + sweep-phone |
| D-018 | Ho tro ket noi Bluetooth PAN (khong can Wi-Fi) voi che do nen nhe 8x (IMA-ADPCM 48 kHz Stereo, 0.58 Mbps) tu dong chon tren Bluetooth/Internet va giu Float32 nguyen ban tren Wi-Fi/USB; dong goi thanh 1 file PhoneAudioBridge.exe chay ngay + tu dong phat hanh GitHub Release theo tag v* | 2026-12-16, chu du an | test ADPCM round-trip Python<->JS + smoke-test EXE + sweep |
| D-019 | THAY THE D-012 (mic_on_demand) & toi gian Cai dat: khi dien thoai ket noi thi tu dong dung ngay micro (CABLE Input) + loa that (tu bo VB-Cable), giu micro lien tuc khong close/reopen; bo cac dropdown chon thiet bi, che do am thanh, tiet kiem pin gay roi; moi goi binary co header 4 byte F32/ADP tu mo ta | 2026-12-16, chu du an | test WebSocket E2E mic -> CABLE Output + sweep |
| D-020 | THAY THE D-018: bo hoan toan tinh nang Bluetooth/ADPCM, tap trung 100% ban Wi-Fi Float32 32-bit nguyen ban (noi thang player -> ctx.destination, bo MediaStreamAudioDestinationNode va bo gain boost ao); khi tat Micro tren dien thoai thi khoi tao lai AudioContext thuan `playback` de loa ngoai iPhone dat 100% am luong goc | 2026-12-16, chu du an | test E2E Float32 + lint + sweep Console/Phone |
