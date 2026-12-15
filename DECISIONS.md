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
| D-008 | Phone Audio Bridge: brand xanh #2563EB, nen trang; control 36px PC, 40px mobile (de cham tren dien thoai) | 2026-12-15, ap AI Pro Design | tokens.css; sweep: heights |
| D-009 | Ba giao dien (web iPhone, Android, cua so PC) dung chung bo token nay va cung luat: khong cham trang thai, khong dau cham giua, khong thanh muc am; trang thai la chu co mau; muc dang chon = nen brand-soft | 2026-12-15 | web: lint + sweep; Android/PC: xem xet (khong co trinh duyet de do) |
| D-010 | Muc micro dang thu tieng hien bang chu "Dang thu tieng" thay cho thanh muc am | 2026-12-15, luat A2 | xem xet |
