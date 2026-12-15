# REGRESSIONS: so loi da gap

Moi loi da sua phai co mot dong: LOP LOI (khong chi cho vua sua), cach quet toan du an, va test giu no khong quay lai.

| Ngay | Loi chu du an gap | Lop loi | Lenh quet toan du an | Test giu |
|---|---|---|---|---|
| 2026-12-15 | Tren dien thoai nut chinh "Dung" thanh trang tren nen trang sau khi cham | R-001: `@media (hover:none)` reset hover cho moi `.ctl`, lam mat nen nut chinh va muc dang chon | `python3 .aipro/sweep.py --only states` | sweep.py: nut chinh phai giu nen khong trang o hover/active/focus |
| 2026-12-15 | Thieu VB-Cable thi nhat ky lap "da ket noi / da ngat" lien tuc | R-002: loi thiet bi dich lam dong ket noi, dien thoai tu noi lai thanh vong lap | grep "close()" trong duong loi MicSink | MicSink giu ket noi, bo du lieu, bao trang thai "Chua co micro ao" |
| 2026-12-15 | Loa tren dien thoai bi nho do nham sang loa trong (earpiece) khi bat micro + loa | R-003: dat `audioSession.type='play-and-record'` ngay khi khoi dong/khong doi ve `'playback'` khi tat mic va bat `echoCancellation: true` trong `getUserMedia` khien trinh duyet chuyen sang che do goi thoai phat ra loa trong | grep `echoCancellation:\s*true` trong `web/` | `web/index.html` giu `audioSession.type='playback'` khi chi phat loa hoac mic dang nghi, tat `echoCancellation`/`noiseSuppression`/`autoGainControl` khi bat Loa va reset `audioSession` khi dung |
| 2026-12-15 | Am thanh truyen di bi rec rec va giam chat luong | R-004: bo dem WASAPI qua nho (10-20ms) + `time.sleep` 15.6ms mac dinh Windows + chan luong WASAPI tren `ws.send_bytes` + khong co jitter buffer/crossfade/drift control + cat VAD 0.015 + nen mono int16 | Kiem tra `blocksize`, `TCP_NODELAY`, `timeBeginPeriod(1)`, khong `run_coroutine_threadsafe(...).result()` trong `_speaker_pump` | `bridge_core.py` (WASAPI 120ms, hang doi gui bat dong bo, MicSink ring buffer + fade + drift) & `web/index.html` (Stereo Float32 Player + Capture nguyen ban) |
