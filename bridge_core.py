"""
Phone Audio Bridge - lõi chạy trên máy tính (chỉ dùng web).

  * HTTPS 55580 (mọi địa chỉ): trang cho điện thoại + WebSocket /ws.
  * HTTP 55581 (chỉ 127.0.0.1): bảng điều khiển /console + API /api/*.

Tiết kiệm pin cho điện thoại (DECISIONS D-012):
  * Một kết nối WebSocket duy nhất mỗi điện thoại, cả hai chiều.
  * Micro theo nhu cầu: máy tính chỉ bảo điện thoại bật micro khi có ứng dụng
    đang thu từ "CABLE Output" (Meet, Zalo, Teams...). Không ai dùng -> điện thoại tắt micro.
  * Loa theo nhu cầu: chỉ gửi âm thanh khi máy tính đang phát tiếng; im lặng thì không gửi gói nào.
  * Điện thoại tự bỏ gói micro khi im lặng (VAD), nên sóng Wi-Fi được nghỉ.
"""

import asyncio
import collections
import datetime
import ipaddress
import json
import os
import socket
import ssl
import struct
import sys
import threading
import time
import warnings

warnings.filterwarnings("ignore", message=".*discontinuity.*")
import numpy as np  # noqa: E402
import soundcard as sc  # noqa: E402

import remote  # noqa: E402

PHONE_PORT = 55580
CONSOLE_PORT = 55581
UDP_PORT = 55585
DISCOVERY_PORT = 55586
VERSION = "3.0"
PKT_F32 = b"F32\x00"
UDP_SPK = b"WCS1"
UDP_MIC = b"WCM1"
UDP_CTL = b"WCH1"


# --------------------------------------------------------------------- tiện ích
def com_init():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None, 0)  # MTA
        except Exception:
            pass


def set_timer_resolution(enable):
    """Đặt độ phân giải bộ định thời Windows về 1 ms để time.sleep() trong WASAPI không ngủ quá 15.6 ms."""
    if sys.platform == "win32":
        try:
            import ctypes
            fn = ctypes.windll.winmm.timeBeginPeriod if enable else ctypes.windll.winmm.timeEndPeriod
            fn(1)
        except Exception:  # noqa: BLE001
            pass


def resource_path(*parts):
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, *parts)


def data_dir():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    path = os.path.join(base, "PhoneAudioBridge")
    os.makedirs(path, exist_ok=True)
    return path


def local_ips():
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ips.append(s.getsockname()[0])
        s.close()
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith(("127.", "169.254.")) and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


def speaker_names():
    try:
        return [s.name for s in sc.all_speakers()]
    except Exception:  # noqa: BLE001
        return []


def find_speaker(name):
    if not name or name == "default":
        return sc.default_speaker()
    for spk in sc.all_speakers():
        if name.lower() in spk.name.lower():
            return spk
    return None


def has_vbcable():
    return any("cable input" in n.lower() for n in speaker_names())


def find_vbcable_input():
    """Luôn tự chọn đúng thiết bị micro ảo CABLE Input của VB-Audio Virtual Cable."""
    for spk in sc.all_speakers():
        if "cable input" in spk.name.lower():
            return spk
    return None


def is_vbcable_name(name):
    low = (name or "").lower()
    return "cable input" in low or "cable in " in low or "vb-audio" in low


def find_loopback_speaker(name, mic_out_name):
    """Chọn loa nguồn để thu loopback, tuyệt đối không thu lại micro ảo VB-Cable (gây hú tít tít / rít)."""
    mic_spk = find_speaker(mic_out_name)
    mic_id = str(mic_spk.id) if mic_spk is not None else None
    try:
        all_spks = list(sc.all_speakers())
    except Exception:  # noqa: BLE001
        all_spks = []

    def is_feedback_device(spk):
        if spk is None:
            return False
        if mic_id and str(spk.id) == mic_id:
            return True
        return is_vbcable_name(spk.name)

    req = find_speaker(name)
    if req is not None and not is_feedback_device(req):
        return req, None

    if not name or name == "default":
        for spk in all_spks:
            if not is_feedback_device(spk):
                return spk, (
                    f"Loa mặc định của Windows đang là VB-Cable (gây hú rít khi bật micro). "
                    f"Đã tự lấy âm thanh từ: {spk.name}. Hãy đổi loa mặc định của Windows về loa thường."
                )
        return None, "Loa mặc định Windows đang là VB-Cable và không tìm thấy loa thật khác"

    return None, "Nguồn loa đang trùng micro ảo VB-Cable (gây hú rít), hãy chọn loa khác trong Cài đặt"


class CaptureWatcher:
    """Cho biết có ứng dụng nào đang thu âm từ micro ảo (CABLE Output) hay không.

    Trả về True/False, hoặc None khi không đo được (khi đó coi như luôn cần micro).
    """

    def __init__(self, match="cable output"):
        self.match = match
        self.ok = sys.platform == "win32"

    def in_use(self):
        if not self.ok:
            return None
        try:
            from pycaw.api.audiopolicy import IAudioSessionControl2
            from pycaw.constants import DEVICE_STATE, EDataFlow
            from pycaw.pycaw import AudioUtilities
            devices = AudioUtilities.GetAllDevices(EDataFlow.eCapture.value, DEVICE_STATE.ACTIVE.value)
            for dev in devices:
                if self.match not in (dev.FriendlyName or "").lower():
                    continue
                enum = dev.AudioSessionManager.GetSessionEnumerator()
                for i in range(enum.GetCount()):
                    sess = enum.GetSession(i)
                    if sess is None:
                        continue
                    if sess.QueryInterface(IAudioSessionControl2).GetState() == 1:  # AudioSessionStateActive
                        return True
                return False
            return None
        except Exception:  # noqa: BLE001
            return None


# ---------------------------------------------------------------- micro (đích)
class MicSink:
    """Nhận PCM (float32 nguyên bản hoặc int16) và phát mượt vào micro ảo (CABLE Input).

    Dùng bộ đệm vòng chống giật (jitter buffer), hiệu chỉnh trôi xung nhịp mềm và fade-in/fade-out
    để loại bỏ hoàn toàn tiếng rẹc rẹc. Thiếu VB-Cable thì bỏ dữ liệu, không đóng kết nối (R-002).
    """

    def __init__(self, bridge, rate, low_latency=False):
        self.bridge = bridge
        self.rate = rate
        self.low_latency = low_latency
        self.cond = threading.Condition()
        self.cap = max(rate * 2, 16384)
        self.ring = np.zeros(self.cap, dtype=np.float32)
        self.w = 0
        self.r = 0.0
        self.avail = 0.0
        self.xfade_from = 0.0
        self.xfade_left = 0
        self.xfade_total = 64 if low_latency else 128
        self.closed = threading.Event()
        self.missing_device = False
        if low_latency:
            self.start_fill = int(rate * 0.025)   # 25 ms prime cho UDP siêu trễ thấp
            self.target_fill = int(rate * 0.030)
            self.lo_fill = int(rate * 0.015)
            self.hi_fill = int(rate * 0.060)
            self.max_fill = int(rate * 0.110)
        else:
            self.start_fill = int(rate * 0.06)
            self.target_fill = int(rate * 0.07)
            self.lo_fill = int(rate * 0.035)
            self.hi_fill = int(rate * 0.13)
            self.max_fill = int(rate * 0.24)
        self.dc_offset = 0.0
        threading.Thread(target=self._run, daemon=True).start()

    @staticmethod
    def _soft_limit(samples):
        """Bộ giới hạn mềm C1 từ ngưỡng ±0.85: nguyên bản 100% dưới 0.85, không vỡ/rè sóng vuông khi tăng gain."""
        abs_s = np.abs(samples)
        over = abs_s > 0.85
        if np.any(over):
            samples[over] = np.sign(samples[over]) * (0.85 + 0.15 * np.tanh((abs_s[over] - 0.85) / 0.15))
        return samples

    def _feed_samples(self, samples):
        n = len(samples)
        if not n:
            return
        # Loại bỏ NaN/Inf và lệch DC của micro MEMS (gây tiếng ù/rè nền)
        if not np.all(np.isfinite(samples)):
            samples = np.nan_to_num(samples, nan=0.0, posinf=1.0, neginf=-1.0)
        self.dc_offset = 0.92 * self.dc_offset + 0.08 * float(samples.mean())
        if abs(self.dc_offset) > 1e-5:
            samples -= self.dc_offset
        gain = float(self.bridge.settings["gain"])
        if abs(gain - 1.0) > 1e-4:
            samples *= gain
            self._soft_limit(samples)
        else:
            np.clip(samples, -1.0, 1.0, out=samples)
        self.bridge.mic_level = max(float(np.max(np.abs(samples))), self.bridge.mic_level * 0.85)
        with self.cond:
            if n >= self.cap:
                samples = samples[-self.cap:]
                n = len(samples)
            first = min(n, self.cap - self.w)
            self.ring[self.w:self.w + first] = samples[:first]
            if first < n:
                self.ring[:n - first] = samples[first:]
            self.w = (self.w + n) % self.cap
            self.avail += n
            if self.avail > self.cap - 256:
                drop = self.avail - self.target_fill
                self.r = (self.r + drop) % self.cap
                self.avail -= drop
                self.xfade_left = 0
            elif self.avail > self.max_fill:
                drop = int(self.avail - self.target_fill)
                self.xfade_from = self.r
                self.xfade_left = self.xfade_total
                self.r = (self.r + drop) % self.cap
                self.avail -= drop
            self.cond.notify()

    def feed(self, data):
        if self.closed.is_set() or self.missing_device or not data:
            return
        raw = data[4:] if (len(data) >= 4 and data[:4] == PKT_F32) else data
        usable = len(raw) & ~3
        if not usable:
            return
        self._feed_samples(np.frombuffer(raw[:usable], dtype="<f4").copy())

    def feed_pcm16(self, data):
        if self.closed.is_set() or self.missing_device or not data:
            return
        usable = len(data) & ~1
        if not usable:
            return
        samples = np.frombuffer(data[:usable], dtype="<i2").astype(np.float32) * (1.0 / 32768.0)
        self._feed_samples(samples)

    def close(self):
        self.closed.set()
        with self.cond:
            self.cond.notify()

    def _pull(self, frame, step):
        """Đọc `frame` mẫu từ bộ đệm vòng (sao chép nguyên bản khi step==1, nội suy mềm khi lệch xung nhịp)."""
        if step == 1.0 and self.r == int(self.r):
            ri = int(self.r)
            first = min(frame, self.cap - ri)
            if first == frame:
                out = self.ring[ri:ri + frame].copy()
            else:
                out = np.concatenate((self.ring[ri:], self.ring[:frame - first]))
            self.r = float((ri + frame) % self.cap)
        else:
            idx = (self.r + np.arange(frame, dtype=np.float64) * step) % self.cap
            i0 = idx.astype(np.int32)
            i1 = (i0 + 1) % self.cap
            frac = (idx - i0).astype(np.float32)
            out = self.ring[i0] + (self.ring[i1] - self.ring[i0]) * frac
            self.r = (self.r + frame * step) % self.cap
        self.avail -= frame * step
        if self.xfade_left > 0:
            k = min(frame, self.xfade_left)
            oi = (int(self.xfade_from) + np.arange(k, dtype=np.int32)) % self.cap
            start = self.xfade_total - self.xfade_left
            alpha = (np.arange(start, start + k, dtype=np.float32) + 0.5) / self.xfade_total
            out[:k] = self.ring[oi] * (1.0 - alpha) + out[:k] * alpha
            self.xfade_from = (self.xfade_from + k) % self.cap
            self.xfade_left -= k
        return out

    def _run(self):
        com_init()
        out = find_vbcable_input()
        if out is None:
            self.missing_device = True
            self.bridge.set_status("mic", "error", "Thiếu VB-Cable")
            return
        frame = max(128, self.rate // 100)  # 10 ms = đúng chu kỳ chuẩn của Windows WASAPI shared-mode (480 mẫu @ 48 kHz)
        wasapi_buf = max(frame * 5, int(self.rate * (0.05 if self.low_latency else 0.12)))
        started = False
        fade_in = 0
        last_sample = 0.0
        try:
            with out.player(samplerate=self.rate, channels=out.channels, blocksize=wasapi_buf) as player:
                while not self.closed.is_set():
                    block = None
                    with self.cond:
                        if not started:
                            if self.avail < self.start_fill:
                                self.cond.wait(0.05)
                                continue
                            started = True
                            fade_in = 128
                        step = 1.0
                        if self.avail > self.hi_fill:
                            step = 1.002
                        elif self.avail < self.lo_fill:
                            step = 0.998
                        if self.avail >= frame * step + 1.0:
                            block = self._pull(frame, step)
                            if fade_in > 0:
                                k = min(frame, fade_in)
                                start = 128 - fade_in
                                ramp = (np.arange(start, start + k, dtype=np.float32) + 0.5) / 128.0
                                block[:k] *= ramp
                                fade_in -= k
                            last_sample = float(block[-1])
                        else:
                            # Hụt gói hoặc dừng micro: hạ biên độ mượt về 0 thay vì cắt ngang gây tiếng tách
                            started = False
                            self.xfade_left = 0
                            rem = int(self.avail)
                            parts = []
                            if rem > 0:
                                tail = self._pull(rem, 1.0)
                                parts.append(tail)
                                last_sample = float(tail[-1])
                            self.avail = 0.0
                            fade_len = min(128, frame)
                            fade = np.linspace(last_sample, 0.0, fade_len, dtype=np.float32)
                            parts.append(fade)
                            parts.append(np.zeros(frame, dtype=np.float32))
                            block = np.concatenate(parts)
                            last_sample = 0.0
                    if block is not None:
                        player.play(block)
        except Exception as e:  # noqa: BLE001
            self.missing_device = True
            self.bridge.log(f"Lỗi phát vào micro ảo: {e}")


# ------------------------------------------------------------------- lõi chính
class Bridge:
    def __init__(self):
        self.settings = {"mic_out": "CABLE Input", "loopback": "default", "gain": 1.0,
                         "cf_mode": "off", "cf_token": "", "cf_domain": ""}
        self._load_settings()
        self.status = {"mic": ("idle", "Chưa kết nối"),
                       "speaker": ("idle", "Chưa kết nối")}
        self.mic_level = 0.0
        self.logs = collections.deque(maxlen=200)
        self.phones = {}            # id -> mô tả điện thoại đang kết nối
        self.phone_url = None
        self.hostname = socket.gethostname()
        self.stop_event = threading.Event()
        self.on_show = None
        self.tunnel = remote.CloudflareTunnel(self.log)
        self.public = remote.PublicIP()
        self.udp = UdpAudioBridge(self)
        self._lock = threading.Lock()

    # ------------------------------------------------------------ trạng thái
    def log(self, msg):
        self.logs.append({"t": time.strftime("%H:%M:%S"), "msg": msg})

    def set_status(self, which, state, text):
        self.status[which] = (state, text)

    def links(self):
        out = []
        ips = local_ips()
        if ips:
            self.phone_url = f"https://{ips[0]}:{PHONE_PORT}"
            out.append({"id": "lan", "label": "Wi-Fi", "url": f"{self.phone_url}/"})
        t = self.tunnel.status()
        if t["state"] == "ok" and t["url"]:
            out.append({"id": "cloudflare", "label": "Cloudflare", "url": f"{t['url']}/"})
        if self.public.ip:
            out.append({"id": "public", "label": "IP công khai",
                        "url": f"https://{self.public.ip}:{PHONE_PORT}/"})
        return out

    def state(self):
        speakers = speaker_names()
        safe = {k: v for k, v in self.settings.items() if k != "cf_token"}
        safe["cf_has_token"] = bool(self.settings.get("cf_token"))
        _, lb_warn = find_loopback_speaker(self.settings["loopback"], self.settings["mic_out"])
        return {
            "links": self.links(),
            "tunnel": self.tunnel.status(),
            "public_ip": self.public.ip,
            "autostart": remote.autostart_enabled(),
            "version": VERSION,
            "hostname": self.hostname,
            "phone_url": self.phone_url,
            "udp_port": UDP_PORT,
            "ips": local_ips(),
            "vbcable": any("cable input" in n.lower() for n in speakers),
            "loopback_warning": lb_warn,
            "speakers": speakers,
            "settings": safe,
            "mic": {"state": self.status["mic"][0], "text": self.status["mic"][1],
                    "level": round(self.mic_level, 3)},
            "speaker": {"state": self.status["speaker"][0], "text": self.status["speaker"][1]},
            "phones": list(self.phones.values()),
            "logs": list(self.logs)[-80:],
        }

    def update_settings(self, patch):
        if "autostart" in patch:
            try:
                remote.set_autostart(bool(patch["autostart"]))
            except OSError as e:
                self.log(f"Không đổi được khởi động cùng Windows: {e}")
        tunnel_changed = any(k in patch for k in ("cf_mode", "cf_token", "cf_domain"))
        if "cf_token" in patch and not str(patch["cf_token"]).strip():
            patch = {k: v for k, v in patch.items() if k != "cf_token"}  # để trống = giữ token cũ
        allowed = {"gain": float, "cf_mode": str, "cf_token": str, "cf_domain": str}
        for k, typ in allowed.items():
            if k in patch:
                try:
                    self.settings[k] = typ(patch[k])
                except (TypeError, ValueError):
                    pass
        self.settings["gain"] = min(3.0, max(0.5, self.settings["gain"]))
        if self.settings["cf_mode"] not in ("off", "quick", "token"):
            self.settings["cf_mode"] = "off"
        self._save_settings()
        if tunnel_changed:
            self.apply_tunnel()
        self.log("Đã lưu cài đặt")

    def _settings_path(self):
        return os.path.join(data_dir(), "settings.json")

    def _load_settings(self):
        try:
            with open(self._settings_path(), encoding="utf-8") as f:
                saved = json.load(f)
            for k in ("gain", "cf_mode", "cf_token", "cf_domain"):
                if k in saved:
                    self.settings[k] = saved[k]
        except Exception:  # noqa: BLE001
            pass
        # Luôn tự động chọn đúng CABLE Input & loa thật trên Windows (D-019 / D-020)
        self.settings["mic_out"] = "CABLE Input"
        self.settings["loopback"] = "default"
        self.settings["gain"] = min(3.0, max(0.5, float(self.settings.get("gain", 1.0))))

    def _save_settings(self):
        try:
            with open(self._settings_path(), "w", encoding="utf-8") as f:
                json.dump(self.settings, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    # ------------------------------------------------------------- khởi động
    def start(self):
        set_timer_resolution(True)
        self._loop_ready = threading.Event()
        threading.Thread(target=self._run_loop, daemon=True).start()
        self._loop_ready.wait(15)
        self.udp.start()
        self.apply_tunnel()

    def apply_tunnel(self):
        st = self.settings
        threading.Thread(target=self.tunnel.apply,
                         args=(st["cf_mode"], st.get("cf_token", ""), st.get("cf_domain", "")),
                         daemon=True).start()

    def shutdown(self):
        self.stop_event.set()
        self.udp.stop()
        self.tunnel.stop()
        set_timer_resolution(False)

    # ------------------------------------------------------------ máy chủ web
    def _run_loop(self):
        from aiohttp import web
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        self.loop = loop
        bridge = self

        def static_route(files):
            async def handler(request):
                name = request.match_info.get("name", "")
                entry = files.get(name)
                if entry is None:
                    raise web.HTTPNotFound()
                parts, ctype = entry
                with open(resource_path(*parts), "rb") as f:
                    body = f.read()
                cache = "no-store" if ctype.startswith("text/") else "max-age=86400"
                return web.Response(body=body, content_type=ctype,
                                    charset="utf-8" if ctype.startswith("text/") else None,
                                    headers={"Cache-Control": cache})
            return handler

        shared = {
            "tokens.css": (("web", "tokens.css"), "text/css"),
            "states.css": (("web", "states.css"), "text/css"),
            "kit.css": (("web", "kit.css"), "text/css"),
            "fonts.css": (("web", "fonts.css"), "text/css"),
            "kit.js": (("web", "kit.js"), "text/javascript"),
            "icon.png": (("assets", "icon.png"), "image/png"),
        }
        for fname in os.listdir(resource_path("web", "fonts")):
            if fname.endswith(".woff2"):
                shared[f"fonts/{fname}"] = (("web", "fonts", fname), "font/woff2")

        # --- trang cho điện thoại (HTTPS, mọi địa chỉ)
        phone_files = dict(shared, **{"": (("web", "index.html"), "text/html")})
        phone_app = web.Application()
        phone_app.router.add_get("/ws", self._phone_ws)
        phone_app.router.add_get("/", static_route(phone_files))
        phone_app.router.add_get("/{name:.+}", static_route(phone_files))

        # --- bảng điều khiển (HTTP, chỉ 127.0.0.1)
        console_files = dict(shared, **{"": (("web", "console.html"), "text/html"),
                                        "console": (("web", "console.html"), "text/html")})

        async def api_state(_request):
            return web.json_response(bridge.state())

        async def api_settings(request):
            try:
                patch = await request.json()
            except Exception:  # noqa: BLE001
                raise web.HTTPBadRequest()
            bridge.update_settings(patch if isinstance(patch, dict) else {})
            return web.json_response(bridge.state())

        async def api_quit(_request):
            loop.call_later(0.3, lambda: os._exit(0))
            return web.json_response({"ok": True})

        @web.middleware
        async def local_only(request, handler):
            if request.remote not in ("127.0.0.1", "::1"):
                raise web.HTTPForbidden()
            return await handler(request)

        console_app = web.Application(middlewares=[local_only])
        console_app.router.add_get("/api/state", api_state)
        console_app.router.add_post("/api/settings", api_settings)
        console_app.router.add_post("/api/quit", api_quit)

        async def api_show(_request):
            if bridge.on_show:
                threading.Thread(target=bridge.on_show, daemon=True).start()
            return web.json_response({"ok": True})

        console_app.router.add_post("/api/show", api_show)

        async def api_qr(request):
            import io
            import qrcode
            url = request.query.get("u") or ""
            qr = qrcode.QRCode(border=2, box_size=8)
            qr.add_data(url)
            qr.make(fit=True)
            buf = io.BytesIO()
            qr.make_image(fill_color="#202124", back_color="white").save(buf, format="PNG")
            return web.Response(body=buf.getvalue(), content_type="image/png",
                                headers={"Cache-Control": "no-store"})

        console_app.router.add_get("/api/qr.png", api_qr)
        console_app.router.add_get("/", static_route(console_files))
        console_app.router.add_get("/{name:.+}", static_route(console_files))

        async def boot():
            for _ in range(30):  # chờ tối đa 3 giây để đưa IP công khai vào chứng chỉ
                if bridge.public.ip:
                    break
                await asyncio.sleep(0.1)
            extra = [bridge.public.ip] if bridge.public.ip else []
            r1 = web.AppRunner(phone_app, access_log=None)
            await r1.setup()
            await web.TCPSite(r1, "0.0.0.0", PHONE_PORT, ssl_context=make_ssl_context(extra)).start()
            await web.TCPSite(r1, "127.0.0.1", remote.TUNNEL_ORIGIN_PORT).start()  # cho cloudflared
            r2 = web.AppRunner(console_app, access_log=None)
            await r2.setup()
            await web.TCPSite(r2, "127.0.0.1", CONSOLE_PORT).start()

        try:
            loop.run_until_complete(boot())
        except OSError as e:
            self.log(f"Không mở được cổng: {e}")
            self.start_error = str(e)
            self._loop_ready.set()
            return
        ips = local_ips()
        self.phone_url = f"https://{ips[0]}:{PHONE_PORT}" if ips else None
        self.log("Đã sẵn sàng" + (f", link cho điện thoại: {self.phone_url}" if self.phone_url else ""))
        self._loop_ready.set()
        loop.run_forever()

    # ------------------------------------------------- một điện thoại = một WS
    async def _phone_ws(self, request):
        from aiohttp import web
        transport = request.transport
        if transport is not None:
            sock = transport.get_extra_info("socket")
            if sock is not None:
                try:
                    sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except OSError:
                    pass
        ws = web.WebSocketResponse(heartbeat=30, max_msg_size=1 << 20)
        await ws.prepare(request)
        peer = request.remote or "?"
        try:
            hello = json.loads((await ws.receive(timeout=15)).data)
        except Exception:  # noqa: BLE001
            return ws
        want_mic = bool(hello.get("mic"))
        want_spk = bool(hello.get("speaker"))
        rate = int(hello.get("rate", 48000))
        if not 8000 <= rate <= 96000:
            return ws
        pid = id(ws)
        device = str(hello.get("device", ""))[:40] or "Điện thoại"
        self.phones[pid] = {"ip": peer, "device": device, "mic": want_mic, "speaker": want_spk}
        self.log(f"{device} ({peer}) đã kết nối")
        session = PhoneSession(self, ws, rate, want_mic, want_spk, device)
        try:
            await session.run()
        finally:
            self.phones.pop(pid, None)
            session.close()
            self.log(f"{device} ({peer}) đã ngắt")
            if not self.phones:
                self.set_status("mic", "idle", "Chưa kết nối")
                self.set_status("speaker", "idle", "Chưa kết nối")
                self.mic_level = 0.0
        return ws


class PhoneSession:
    """Điều phối một điện thoại qua Wi-Fi: truyền IEEE Float32 nguyên bản 100% hai chiều."""

    SILENCE = 0.0001       # -80 dBFS: giữ trọn cả đoạn nhạc nhỏ / đuôi âm thanh
    SPEAKER_HANG = 2.0     # giữ gửi thêm 2 giây sau khi hết tiếng
    MIC_HOLD_OFF = 60.0    # giữ micro thêm 60 giây sau khi app PC ngừng thu âm rồi mới trả về loa ngoài Media

    def __init__(self, bridge, ws, rate, want_mic, want_spk, device):
        self.bridge, self.ws, self.rate = bridge, ws, rate
        self.want_mic, self.want_spk, self.device = want_mic, want_spk, device
        self.sink = None
        self.done = threading.Event()
        self._mic_on = False
        try:
            self.mic_hold_off = max(0.5, float(os.environ.get("PAB_MIC_HOLD_OFF", str(self.MIC_HOLD_OFF))))
        except ValueError:
            self.mic_hold_off = self.MIC_HOLD_OFF

    def close(self):
        self.done.set()
        if self.sink:
            self.sink.close()

    async def send_cmd(self, **cmd):
        if not self.ws.closed:
            try:
                await self.ws.send_str(json.dumps(cmd))
            except Exception:  # noqa: BLE001
                pass

    def _mic_watcher(self, loop):
        """Theo dõi Windows xem có app nào (Meet/Zalo/Discord/Ghi âm...) đang thu từ CABLE Output hay không.

        - Khi PC rảnh: giữ điện thoại thuần phát Media 100% (loa ngoài to chuẩn, không báo Âm lượng cuộc gọi).
        - Khi có app PC dùng micro: bật micro điện thoại ngay và giữ suốt phiên + thêm 60 giây sau khi nói xong
          để không bị ngắt quãng giữa chừng; hết 60 giây không dùng mới trả lại loa ngoài Media.
        """
        com_init()
        watcher = CaptureWatcher()
        last_sent = None
        idle_since = None
        while not self.done.is_set() and not self.ws.closed:
            if not self.want_mic:
                last_sent = None
                idle_since = None
                self.done.wait(0.3)
                continue
            used = watcher.in_use()
            if used is None:
                desired = False
            elif used:
                idle_since = None
                desired = True
            else:
                if last_sent is True:
                    if idle_since is None:
                        idle_since = time.monotonic()
                    desired = (time.monotonic() - idle_since) < self.mic_hold_off
                else:
                    desired = False
            if desired != last_sent:
                last_sent = desired
                self._mic_on = desired
                if not desired:
                    self.bridge.mic_level = 0.0
                    if self.sink is None or not self.sink.missing_device:
                        self.bridge.set_status("mic", "wait", "Chờ app gọi")
                    if idle_since is not None:
                        self.bridge.log("Hết 60 giây không dùng micro — đã trả lại loa ngoài Media")
                else:
                    if self.sink is None or not self.sink.missing_device:
                        self.bridge.set_status("mic", "ok", "Đang dùng")
                    self.bridge.log("Phát hiện app PC dùng micro — đã bật micro điện thoại")
                loop.call_soon_threadsafe(asyncio.ensure_future, self.send_cmd(cmd="mic", on=desired))
            self.done.wait(0.3)

    async def run(self):
        from aiohttp import web
        tasks = []
        loop = asyncio.get_event_loop()
        if self.want_mic:
            self.sink = MicSink(self.bridge, self.rate)
            if not self.sink.missing_device:
                self.bridge.set_status("mic", "wait", "Chờ app gọi")
        else:
            self.bridge.set_status("mic", "idle", "Tắt")
        threading.Thread(target=self._mic_watcher, args=(loop,), daemon=True).start()
        if self.want_spk:
            spk_q = asyncio.Queue(maxsize=12)
            tasks.append(asyncio.ensure_future(self._speaker_sender(spk_q)))
            threading.Thread(target=self._speaker_pump, args=(loop, spk_q), daemon=True).start()
        else:
            self.bridge.set_status("speaker", "idle", "Tắt")
        try:
            async for msg in self.ws:
                if msg.type == web.WSMsgType.BINARY:
                    self.want_mic = True
                    if self.sink is None or self.sink.closed.is_set():
                        self.sink = MicSink(self.bridge, self.rate)
                    self.sink.feed(msg.data)
                    if not self.sink.missing_device and self.bridge.status["mic"][0] != "ok":
                        self.bridge.set_status("mic", "ok", "Đang dùng")
                elif msg.type == web.WSMsgType.TEXT:
                    try:
                        c = json.loads(msg.data)
                    except Exception:  # noqa: BLE001
                        c = {}
                    if c.get("cmd") == "log" and c.get("msg"):
                        self.bridge.log(f"{self.device}: {str(c.get('msg'))[:160]}")
                    elif c.get("cmd") == "mic_state":
                        on = bool(c.get("on"))
                        self.want_mic = on
                        if not on:
                            self._mic_on = False
                            self.bridge.set_status("mic", "idle", "Tắt")
                            self.bridge.mic_level = 0.0
                        else:
                            if self.sink is None or self.sink.closed.is_set():
                                self.sink = MicSink(self.bridge, self.rate)
                            if not self.sink.missing_device:
                                self.bridge.set_status("mic", "ok", "Đang dùng")
                elif msg.type in (web.WSMsgType.CLOSE, web.WSMsgType.ERROR):
                    break
        finally:
            for t in tasks:
                t.cancel()

    @staticmethod
    def _enqueue_speaker(spk_q, pcm):
        if spk_q.full():
            try:
                spk_q.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            spk_q.put_nowait(pcm)
        except asyncio.QueueFull:
            pass

    async def _speaker_sender(self, spk_q):
        try:
            while not self.done.is_set() and not self.ws.closed:
                pcm = await spk_q.get()
                if self.done.is_set() or self.ws.closed:
                    break
                await self.ws.send_bytes(pcm)
        except (asyncio.CancelledError, ConnectionResetError, RuntimeError):
            pass
        except Exception:  # noqa: BLE001
            pass

    @staticmethod
    def _encode_speaker(data):
        if data.ndim == 1:
            arr = np.column_stack((data, data))
        elif data.shape[1] == 1:
            arr = np.repeat(data, 2, axis=1)
        else:
            arr = data[:, :2]
        arr = np.clip(arr, -1.0, 1.0)
        return PKT_F32 + np.ascontiguousarray(arr, dtype="<f4").tobytes()

    def _speaker_pump(self, loop, spk_q):
        com_init()
        block = self.rate // 50                      # 20 ms mỗi gói gửi
        wasapi_buf = max(block * 6, int(self.rate * 0.12))  # bộ đệm WASAPI 120 ms chống đứt quãng
        try:
            spk, warn = find_loopback_speaker(self.bridge.settings["loopback"], self.bridge.settings["mic_out"])
            if warn:
                self.bridge.log(warn)
            if spk is None:
                self.bridge.set_status("speaker", "error", warn or "Không tìm thấy loa")
                return
            src = sc.get_microphone(id=str(spk.id), include_loopback=True)
            last_sound = 0.0
            sending = False
            with src.recorder(samplerate=self.rate, channels=src.channels, blocksize=wasapi_buf) as rec:
                while not self.done.is_set() and not self.ws.closed:
                    data = rec.record(numframes=block)
                    now = time.monotonic()
                    if float(np.max(np.abs(data))) > self.SILENCE:
                        last_sound = now
                    active = (now - last_sound) < self.SPEAKER_HANG
                    if active != sending:
                        was_sending = sending
                        sending = active
                        text = "Đang phát" if active else "Chờ âm thanh"
                        self.bridge.set_status("speaker", "ok" if active else "wait", text)
                        if was_sending and not active:
                            # Gửi 1 gói fade-out mượt về 0 trước khi tạm nghỉ để điện thoại không kêu tách
                            ramp = np.linspace(1.0, 0.0, len(data), dtype=np.float32)
                            tail = data * (ramp[:, None] if data.ndim == 2 else ramp)
                            pcm = self._encode_speaker(tail)
                            if pcm:
                                loop.call_soon_threadsafe(self._enqueue_speaker, spk_q, pcm)
                            continue
                    if not active:
                        continue  # im lặng: không gửi gì, điện thoại được nghỉ
                    pcm = self._encode_speaker(data)
                    if pcm:
                        loop.call_soon_threadsafe(self._enqueue_speaker, spk_q, pcm)
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------- máy chủ UDP độ trễ thấp (Android Native)
class UdpAudioBridge:
    """Truyền âm thanh hai chiều qua UDP 55585 (gói 5 ms dưới MTU, độ trễ ~15-25 ms) + phát hiện tự động LAN 55586.

    Giao thức (header 8 byte = 4 byte magic + uint32 little-endian seq):
      - WCS1: PC -> Android (48 kHz Stereo 16-bit PCM, 240 mẫu = 5 ms = 960 byte)
      - WCM1: Android -> PC (48 kHz Mono 16-bit PCM, 240 mẫu = 5 ms = 480 byte)
      - WCH1: JSON điều khiển (hello / ack / discover / bye)
    """

    RATE = 48000
    BLOCK = 240           # 5 ms @ 48 kHz (968 byte stereo / 488 byte mono -> không phân mảnh MTU)
    SILENCE = 0.0001
    SPEAKER_HANG = 2.0
    CLIENT_TIMEOUT = 5.0

    def __init__(self, bridge):
        self.bridge = bridge
        self.sock = None
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.clients = {}  # (ip, port) -> dict(device, mic, speaker, rate, last_seen, sink, pid)
        self._has_speaker_client = threading.Event()

    def start(self):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            try:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 262144)
                s.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 262144)
            except OSError:
                pass
            s.bind(("0.0.0.0", UDP_PORT))
            s.settimeout(0.5)
            self.sock = s
        except OSError as e:
            self.bridge.log(f"Không mở được cổng UDP {UDP_PORT}: {e}")
            return
        threading.Thread(target=self._recv_loop, daemon=True).start()
        threading.Thread(target=self._speaker_loop, daemon=True).start()
        threading.Thread(target=self._beacon_loop, daemon=True).start()
        self.bridge.log(f"Android Native UDP sẵn sàng (cổng {UDP_PORT}, tự tìm PC cổng {DISCOVERY_PORT})")

    def stop(self):
        self.stop_event.set()
        self._has_speaker_client.set()
        with self.lock:
            for c in list(self.clients.values()):
                if c.get("sink"):
                    c["sink"].close()
                self.bridge.phones.pop(c["pid"], None)
            self.clients.clear()
        if self.sock:
            try:
                self.sock.close()
            except OSError:
                pass
            self.sock = None

    def _send_ctl(self, addr, obj):
        if not self.sock:
            return
        try:
            payload = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.sock.sendto(UDP_CTL + struct.pack("<I", 0) + payload, addr)
        except OSError:
            pass

    def _refresh_speaker_flag(self):
        if any(c["speaker"] for c in self.clients.values()):
            self._has_speaker_client.set()
        else:
            self._has_speaker_client.clear()

    def _drop_client(self, addr, reason=""):
        c = self.clients.pop(addr, None)
        if not c:
            return
        if c.get("sink"):
            c["sink"].close()
        self.bridge.phones.pop(c["pid"], None)
        self._refresh_speaker_flag()
        self.bridge.log(f"{c['device']} ({addr[0]}) đã ngắt UDP" + (f" ({reason})" if reason else ""))
        if not self.bridge.phones:
            self.bridge.set_status("mic", "idle", "Chưa kết nối")
            self.bridge.set_status("speaker", "idle", "Chưa kết nối")
            self.bridge.mic_level = 0.0

    def _reap_stale(self):
        now = time.monotonic()
        with self.lock:
            stale = [a for a, c in self.clients.items() if now - c["last_seen"] > self.CLIENT_TIMEOUT]
            for a in stale:
                self._drop_client(a, "mất tín hiệu")

    def _handle_ctl(self, addr, raw_json):
        try:
            msg = json.loads(raw_json.decode("utf-8", errors="ignore"))
        except Exception:  # noqa: BLE001
            return
        cmd = msg.get("cmd")
        if cmd == "discover":
            ips = local_ips()
            self._send_ctl(addr, {
                "cmd": "beacon",
                "app": "WaveCast",
                "v": VERSION,
                "host": self.bridge.hostname,
                "port": UDP_PORT,
                "ip": ips[0] if ips else "",
            })
            return
        if cmd == "bye":
            with self.lock:
                self._drop_client(addr)
            return
        if cmd == "hello":
            device = str(msg.get("device", "Android"))[:40] or "Android"
            want_mic = bool(msg.get("mic", True))
            want_spk = bool(msg.get("speaker", True))
            rate = int(msg.get("rate", self.RATE))
            if not 16000 <= rate <= 48000:
                rate = self.RATE
            now = time.monotonic()
            with self.lock:
                # Nếu cùng IP đổi cổng UDP (Android vừa khởi động lại dịch vụ), dọn phiên cũ trước
                old_same_ip = [a for a in self.clients if a[0] == addr[0] and a != addr]
                for oa in old_same_ip:
                    self._drop_client(oa, "kết nối mới")
                c = self.clients.get(addr)
                if c is None:
                    pid = f"udp:{addr[0]}:{addr[1]}"
                    sink = MicSink(self.bridge, rate, low_latency=True) if want_mic else None
                    c = {"device": device, "mic": want_mic, "speaker": want_spk,
                         "rate": rate, "last_seen": now, "sink": sink, "pid": pid}
                    self.clients[addr] = c
                    self.bridge.phones[pid] = {
                        "ip": addr[0], "device": f"{device} (Android UDP)",
                        "mic": want_mic, "speaker": want_spk,
                    }
                    self.bridge.log(f"{device} ({addr[0]}) đã kết nối Android UDP")
                    if want_mic and sink and not sink.missing_device:
                        self.bridge.set_status("mic", "ok", "Đang dùng")
                    elif not want_mic:
                        self.bridge.set_status("mic", "idle", "Tắt")
                    if want_spk:
                        self.bridge.set_status("speaker", "wait", "Chờ âm thanh")
                    else:
                        self.bridge.set_status("speaker", "idle", "Tắt")
                else:
                    c["last_seen"] = now
                    c["device"] = device
                    if c["mic"] != want_mic:
                        c["mic"] = want_mic
                        if want_mic and (c["sink"] is None or c["sink"].closed.is_set()):
                            c["sink"] = MicSink(self.bridge, rate, low_latency=True)
                            if not c["sink"].missing_device:
                                self.bridge.set_status("mic", "ok", "Đang dùng")
                        elif not want_mic and c["sink"]:
                            c["sink"].close()
                            c["sink"] = None
                            self.bridge.set_status("mic", "idle", "Tắt")
                            self.bridge.mic_level = 0.0
                    c["speaker"] = want_spk
                    self.bridge.phones[c["pid"]] = {
                        "ip": addr[0], "device": f"{device} (Android UDP)",
                        "mic": want_mic, "speaker": want_spk,
                    }
                self._refresh_speaker_flag()
            self._send_ctl(addr, {"cmd": "ack", "host": self.bridge.hostname, "v": VERSION, "rate": self.RATE})

    def _recv_loop(self):
        last_reap = time.monotonic()
        while not self.stop_event.is_set() and self.sock:
            try:
                data, addr = self.sock.recvfrom(4096)
            except socket.timeout:
                if time.monotonic() - last_reap >= 1.0:
                    last_reap = time.monotonic()
                    self._reap_stale()
                continue
            except OSError:
                break
            if len(data) < 8:
                continue
            tag = data[:4]
            payload = data[8:]
            if tag == UDP_MIC:
                with self.lock:
                    c = self.clients.get(addr)
                    if c is not None:
                        c["last_seen"] = time.monotonic()
                        sink = c.get("sink")
                        if c["mic"] and (sink is None or sink.closed.is_set()):
                            sink = MicSink(self.bridge, c["rate"], low_latency=True)
                            c["sink"] = sink
                    else:
                        sink = None
                if sink is not None:
                    sink.feed_pcm16(payload)
                    if not sink.missing_device and self.bridge.status["mic"][0] != "ok":
                        self.bridge.set_status("mic", "ok", "Đang dùng")
            elif tag == UDP_CTL:
                self._handle_ctl(addr, payload)
            if time.monotonic() - last_reap >= 1.5:
                last_reap = time.monotonic()
                self._reap_stale()

    @staticmethod
    def _encode_pcm16_stereo(data):
        if data.ndim == 1:
            arr = np.column_stack((data, data))
        elif data.shape[1] == 1:
            arr = np.repeat(data, 2, axis=1)
        else:
            arr = data[:, :2]
        pcm = np.rint(np.clip(arr, -1.0, 1.0) * 32767.0).astype("<i2")
        return np.ascontiguousarray(pcm).tobytes()

    def _speaker_loop(self):
        com_init()
        wasapi_buf = self.BLOCK * 8  # 40 ms WASAPI buffer (4 chu kỳ 10 ms chuẩn Windows, không hụt mẫu)
        seq = 0
        while not self.stop_event.is_set():
            self._has_speaker_client.wait(0.5)
            if self.stop_event.is_set() or not self._has_speaker_client.is_set():
                continue
            try:
                spk, warn = find_loopback_speaker(self.bridge.settings["loopback"], self.bridge.settings["mic_out"])
                if spk is None:
                    if warn:
                        self.bridge.set_status("speaker", "error", warn)
                    self.stop_event.wait(1.0)
                    continue
                src = sc.get_microphone(id=str(spk.id), include_loopback=True)
                last_sound = 0.0
                sending = False
                with src.recorder(samplerate=self.RATE, channels=src.channels, blocksize=wasapi_buf) as rec:
                    while not self.stop_event.is_set() and self._has_speaker_client.is_set():
                        data = rec.record(numframes=self.BLOCK)
                        now = time.monotonic()
                        if float(np.max(np.abs(data))) > self.SILENCE:
                            last_sound = now
                        active = (now - last_sound) < self.SPEAKER_HANG
                        if active != sending:
                            was_sending = sending
                            sending = active
                            self.bridge.set_status("speaker", "ok" if active else "wait",
                                                   "Đang phát" if active else "Chờ âm thanh")
                            if was_sending and not active:
                                ramp = np.linspace(1.0, 0.0, len(data), dtype=np.float32)
                                tail = data * (ramp[:, None] if data.ndim == 2 else ramp)
                                pkt = UDP_SPK + struct.pack("<I", seq & 0xFFFFFFFF) + self._encode_pcm16_stereo(tail)
                                seq += 1
                                self._broadcast_audio(pkt)
                                continue
                        if not active:
                            continue
                        pkt = UDP_SPK + struct.pack("<I", seq & 0xFFFFFFFF) + self._encode_pcm16_stereo(data)
                        seq += 1
                        self._broadcast_audio(pkt)
            except Exception:  # noqa: BLE001
                self.stop_event.wait(0.5)

    def _broadcast_audio(self, pkt):
        if not self.sock:
            return
        with self.lock:
            targets = [a for a, c in self.clients.items() if c["speaker"]]
        for addr in targets:
            try:
                self.sock.sendto(pkt, addr)
            except OSError:
                pass

    def _beacon_loop(self):
        """Phát gói UDP broadcast mỗi 1.5 giây để Android tự tìm lại PC ngay cả khi IP đổi sau khi khởi động lại."""
        while not self.stop_event.is_set() and self.sock:
            ips = local_ips()
            payload = json.dumps({
                "app": "WaveCast",
                "v": VERSION,
                "host": self.bridge.hostname,
                "port": UDP_PORT,
                "ip": ips[0] if ips else "",
            }, ensure_ascii=False).encode("utf-8")
            targets = {"255.255.255.255"}
            for ip in ips:
                parts = ip.split(".")
                if len(parts) == 4:
                    targets.add(f"{parts[0]}.{parts[1]}.{parts[2]}.255")
            for dst in targets:
                try:
                    self.sock.sendto(payload, (dst, DISCOVERY_PORT))
                except OSError:
                    pass
            self.stop_event.wait(1.5)


# ------------------------------------------------------------- chứng chỉ HTTPS
def make_ssl_context(extra_ips=()):
    cert_path = os.path.join(data_dir(), "cert.pem")
    key_path = os.path.join(data_dir(), "key.pem")
    ips = local_ips() + [ip for ip in extra_ips if ip]
    need_new = not (os.path.exists(cert_path) and os.path.exists(key_path))
    if not need_new:
        try:
            from cryptography import x509
            with open(cert_path, "rb") as f:
                cert = x509.load_pem_x509_certificate(f.read())
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            have = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
            if not set(ips) <= have:
                need_new = True
        except Exception:  # noqa: BLE001
            need_new = True
    if need_new:
        _create_cert(cert_path, key_path, ips)
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain(cert_path, key_path)
    return ctx


def _create_cert(cert_path, key_path, ips):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Phone Audio Bridge")])
    alt = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]
    for ip in ips:
        try:
            alt.append(x509.IPAddress(ipaddress.ip_address(ip)))
        except ValueError:
            pass
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder()
            .subject_name(name).issuer_name(name)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1))
            .not_valid_after(now + datetime.timedelta(days=397))
            .add_extension(x509.SubjectAlternativeName(alt), critical=False)
            .sign(key, hashes.SHA256()))
    with open(key_path, "wb") as f:
        f.write(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                  serialization.NoEncryption()))
    with open(cert_path, "wb") as f:
        f.write(cert.public_bytes(serialization.Encoding.PEM))
