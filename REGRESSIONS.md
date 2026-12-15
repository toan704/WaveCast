# REGRESSIONS: so loi da gap

Moi loi da sua phai co mot dong: LOP LOI (khong chi cho vua sua), cach quet toan du an, va test giu no khong quay lai.

| Ngay | Loi chu du an gap | Lop loi | Lenh quet toan du an | Test giu |
|---|---|---|---|---|
| 2026-12-15 | Tren dien thoai, cham "Bat dau" xong nut chinh "Dung" thanh trang tren nen trang (mat chu) | R-001: khoi `@media (hover:none)` reset hover cho moi `.ctl` nen nut chinh va muc dang chon mat nen khi hover "dinh" sau khi cham | `python3 .aipro/sweep.py --only states` (khung mobile) | sweep.py: nut chinh phai giu nen khong trang o hover/active/focus ("nut chinh mat nen ... (R-001)"); da chung minh bat duoc voi CSS cu: 3 FAIL |
| 2026-12-15 | Loa tren dien thoai bi nho do nham sang loa trong (earpiece) khi bat micro + loa | R-002: dung nguon thu giong goi dien (`VOICE_COMMUNICATION` tren Android / `echoCancellation: true` tren trinh duyet) khien he dieu hanh chuyen sang `MODE_IN_COMMUNICATION` va phat ra loa trong | Quet toan du an tim `VOICE_COMMUNICATION`, `MODE_IN_COMMUNICATION`, `echoCancellation: true` | AudioService.java dung `AudioSource.MIC` + `AudioManager.MODE_NORMAL`; index.html tat `echoCancellation` (va `noiseSuppression`/`autoGainControl` khi bat Loa) va reset `navigator.audioSession.type` khi dung |
