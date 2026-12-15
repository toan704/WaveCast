<!-- AI-PRO-DESIGN -->
# Dự án dùng AI Pro Design

Trước mọi thay đổi giao diện, làm theo thứ tự:
1. Đọc `DECISIONS.md` và `REGRESSIONS.md`: luật của chủ dự án, không được vi phạm.
2. Đọc skill `ai-pro-design` nếu có; không thì đọc `.aipro/RULES.md`.
3. Chỉ dùng component và token của kit (`tokens.css`, `states.css`, kit). Cần kiểu mới thì mở rộng kit, không viết CSS lẻ.
4. Sau khi sửa: chạy `python3 .aipro/lint.py .` và `python3 .aipro/sweep.py`. Chưa xanh thì chưa báo xong.
5. Sửa lỗi xong: quét cả dự án tìm cùng lớp lỗi, thêm kiểm tra, ghi `REGRESSIONS.md`.
6. Báo cáo bằng số đo (px, ms, màu tính toán), không bằng lời khẳng định.

Widget mới (popover, dropdown, bộ chọn): khai báo `popovers` trong `.aipro/sweep.json` và chạy sweep (hợp đồng B10: đúng cao, đóng khi bấm ra ngoài và Esc).
Giao agent: tạo Task `[agent] việc`, cuối cùng báo bảng "agent | việc | phát hiện | đã sửa" và ghi `.aipro/TEAM-LOG.md`.
Chủ dự án chốt quy tắc mới (câu có "từ nay", "luôn luôn", "đừng bao giờ", "tôi ghét"): ghi ngay vào `DECISIONS.md` kèm cách kiểm tra tự động.
Phản hồi "vẫn lỗi": đo bằng `sweep` trước; nếu sweep không bắt được thì thêm kiểm tra rồi mới sửa.
Đội agent ở `.claude/agents/`: `design-guardian` (canh luật), `ui-measure-auditor` (đo), `bug-class-sweeper` (quét lớp lỗi), `decision-keeper` (ghi sổ), cùng các agent ECC (planner, code-reviewer, e2e-runner…).

<!-- AI-PRO-DESIGN -->
