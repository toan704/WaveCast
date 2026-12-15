# Bộ luật AI Pro Design

Luật cứng (vi phạm là lỗi, máy sẽ bắt). Mỗi luật ghi cách kiểm tra tự động: `lint` (đọc mã) hoặc `sweep` (đo bằng trình duyệt).

## A. Hình thức
| # | Luật | Kiểm tra |
|---|---|---|
| A1 | Nền trắng, gọn, kiểu CRM. Giọng thương mại, chữ tối thiểu, mỗi nút là icon kèm 1–2 chữ | xem xét |
| A2 | Không emoji, không chấm trạng thái, không dấu chấm giữa `·`, không thanh tiến trình trang trí, không nút hiện/ẩn mật khẩu, không avatar chữ cái | lint: no-emoji, no-middot |
| A3 | Mọi control (nút, ô nhập, chọn) cùng chiều cao qua token `--h-ctrl` (32px, 36px mobile), `--h-ctrl-sm` | lint: no-hardcoded-control-height; sweep: heights |
| A4 | Cỡ chữ thân 13px, bo 8px, mọi giá trị lấy từ token | tokens.css |
| A5 | Icon đóng, xoá, copy thống nhất một bộ. Cặp Hủy/Lưu là một component duy nhất | kit |
| A6 | Không hiện thanh cuộn; bảng lấp đầy chiều cao và cuộn bên trong | lint: no-visible-scrollbar-hint; sweep: scrollbar |
| A7 | Trạng thái chọn = nền nhạt (`--brand-soft`), không viền đậm | states.css |

## B. Tương tác và trạng thái
| # | Luật | Kiểm tra |
|---|---|---|
| B1 | Hover, focus, chạm KHÔNG bao giờ có viền, nền hoặc chữ đen/đỏ. Mọi thứ bấm được hover giống nhau (`--hov-bg`, `--hov-bd`) | lint: no-state-border-black-red; sweep: states |
| B2 | Nút chính luôn chữ trắng ở mọi trạng thái, kể cả chạm trên mobile (`@media (hover:none)` không được đổi màu chữ) | sweep: states |
| B3 | Một ma trận trạng thái duy nhất cho mọi thứ bấm được (states.css); không viết `:hover` riêng nơi khác | lint |
| B4 | Không có giao diện mặc định của trình duyệt: không `title=` (dùng `data-tip` + `aria-label`), không `alert/confirm/prompt`, không picker ngày giờ gốc, không nút tăng/giảm ô số | lint: no-native-* |
| B5 | Toast tối giản, một dòng ngắn, không phân tích dài | xem xét |
| B6 | Popup lớn, căn giữa kể cả mobile, vừa màn hình, KHÔNG tự focus vào ô nhập (không bật bàn phím) | sweep: modal-center, modal-fit; lint: no-autofocus |
| B7 | Một bộ chọn khoảng ngày dùng chung mọi nơi (khách và admin) | kit |
| B8 | Mobile không phóng to khi focus ô nhập (ô nhập 16px trên mobile) và chặn pinch-zoom | lint: no-small-input-font |
| B10 | **Hợp đồng widget (popover, dropdown, bộ chọn, menu):** (a) nút mở cao bằng control chuẩn (`--h-ctrl`); (b) chỉ hiện khi có `.open`, và `:not(.open){display:none}`; (c) bấm ra ngoài đóng, phím Esc đóng; (d) mở không làm trang nhảy; (e) mobile vừa màn hình. Khai báo trong `sweep.json > popovers` ngay khi tạo widget | lint: no-forced-display-on-popup; sweep: popovers |
| B9 | Cảm giác app: không chọn chữ ngoài ý muốn, `touch-action: manipulation`, không trễ 300ms | states.css |

## C. Chuyển động
| # | Luật | Kiểm tra |
|---|---|---|
| C1 | Nhanh, kiểu Apple: 120–200ms, easing `--ease-apple` (mạnh lúc đầu, dừng gọn). Chuyển tab ≤ 0,2 giây | sweep: timing |
| C2 | Không nảy (bounce) ở tab và nút | lint: no-bounce-easing |
| C3 | Animation luôn chạy, kể cả khi hệ điều hành bật "giảm chuyển động". Cấm khối `@media (prefers-reduced-motion)` chặn animation | lint: no-reduced-motion-opt-out |
| C4 | Mọi nhóm tab/menu/chọn cùng loại dùng chung một chỉ báo trượt, khai báo bằng một dòng cấu hình | kit (slide) |
| C5 | Mở/đóng popup có hiệu ứng ra từ điểm bấm, dùng chung | kit |
| C6 | Thời lượng người dùng đặt (splash…) phải đúng từng giây đã cài, đã gồm cả phần mờ dần; đo bằng đồng hồ thật | sweep: timing |

## D. Dữ liệu và phản hồi
| # | Luật | Kiểm tra |
|---|---|---|
| D1 | Vẽ ngay từ dữ liệu có sẵn, tải mới ở nền rồi vẽ lại (stale-while-revalidate). Không để khung trống chờ mạng | sweep: timing với mạng chậm |
| D2 | Trạng thái rỗng, đang tải, lỗi đều có thiết kế; khung không nhấp nháy khi F5 | sweep: pages |
| D3 | Không lộ nhà cung cấp/API cho khách; thông báo lỗi nói việc cần làm, không đổ lỗi hệ thống | xem xét |

## E. Cấu trúc mã (đệ quy, tái sử dụng)
| # | Luật | Kiểm tra |
|---|---|---|
| E1 | Một nguồn sự thật: token → states → kit → trang. Cấm CSS lẻ cho nút/ô nhập ngoài kit | lint |
| E2 | Cần kiểu mới: mở rộng kit rồi dùng; không sao chép | review |
| E3 | Thành phần lặp (hàng công cụ, bảng, popup, bộ lọc) đều là hàm của kit nhận cấu hình | kit |
| E4 | File sinh ra (build) không sửa tay; sửa nguồn rồi build lại | quy trình |

## F. Quy trình bắt buộc cho AI
1. Đọc `DECISIONS.md`, `REGRESSIONS.md` trước khi sửa.
2. Làm bằng kit. 3. Chạy `lint` và `sweep`. Chưa xanh = chưa xong.
4. Sửa lỗi xong: đặt tên LỚP lỗi, quét toàn dự án, thêm kiểm tra, ghi `REGRESSIONS.md`.
5. Báo cáo bằng số đo, không bằng lời khẳng định. 6. Quy tắc mới của chủ dự án → ghi `DECISIONS.md` ngay.

## Ma trận khung nhìn bắt buộc đo
pc 1280x800, tablet dọc 768x1024, tablet ngang 1024x768, mobile 390x844. Popup/drawer căn giữa ở mọi độ rộng ≤900px. Sửa breakpoint thì đo thêm 600/601, 900/901.
