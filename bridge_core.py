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
warnings.filterwarnings("ignore", category=DeprecationWarning, module="audioop")
import audioop  # noqa: E402
import numpy as np  # noqa: E402
import soundcard as sc  # noqa: E402

import remote  # noqa: E402

PHONE_PORT = 55580
CONSOLE_PORT = 55581
VERSION = "2.2.2"
PKT_F32 = b"F32\x00"
PKT_ADP = b"ADP\x00"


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


def network_interfaces():
    """Phân loại địa chỉ IPv4 theo loại mạng: lan (Wi-Fi/Ethernet), bluetooth (PAN), usb (Tethering)."""
    groups = {"lan": [], "bluetooth": [], "usb": []}
    seen = set()
    try:
        import psutil
        stats = psutil.net_if_stats()
        for name, addrs in psutil.net_if_addrs().items():
            st = stats.get(name)
            if st is not None and not st.isup:
                continue
            low = name.lower()
            if any(k in low for k in ("bluetooth", "bthpan")) or " pan" in low:
                kind = "bluetooth"
            elif any(k in low for k in ("rndis", "apple mobile", "usb")):
                kind = "usb"
            else:
                kind = "lan"
            for a in addrs:
                if a.family != socket.AF_INET:
                    continue
                ip = a.address
                if ip.startswith(("127.", "169.254.")) or ip in seen:
                    continue
                seen.add(ip)
                groups[kind].append(ip)
    except Exception:  # noqa: BLE001
        pass

    # Đảm bảo IP tuyến mặc định đứng đầu danh sách lan nếu thuộc lan
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        primary = s.getsockname()[0]
        s.close()
        if not primary.startswith(("127.", "169.254.")):
            if primary in groups["lan"]:
                groups["lan"].remove(primary)
                groups["lan"].insert(0, primary)
            elif primary not in seen:
                groups["lan"].insert(0, primary)
                seen.add(primary)
    except OSError:
        pass
    try:
        for ip in socket.gethostbyname_ex(socket.gethostname())[2]:
            if not ip.startswith(("127.", "169.254.")) and ip not in seen:
                groups["lan"].append(ip)
                seen.add(ip)
    except OSError:
        pass
    return groups


def local_ips():
    g = network_interfaces()
    return g["lan"] + g["bluetooth"] + g["usb"]


def is_same_subnet24(ip_a, ip_b):
    try:
        a = ip_a.split(".")
        b = ip_b.split(".")
        return len(a) == 4 and len(b) == 4 and a[:3] == b[:3]
    except Exception:  # noqa: BLE001
        return False


def is_private_ip(ip):
    try:
        return ipaddress.ip_address(ip).is_private
    except ValueError:
        return False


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

    def __init__(self, bridge, rate, fmt="f32"):
        self.bridge = bridge
        self.rate = rate
        self.fmt = fmt
        self.sample_bytes = 4 if fmt == "f32" else 2
        self.cond = threading.Condition()
        self.cap = max(rate * 2, 16384)
        self.ring = np.zeros(self.cap, dtype=np.float32)
        self.w = 0
        self.r = 0.0
        self.avail = 0.0
        self.xfade_from = 0.0
        self.xfade_left = 0
        self.xfade_total = 128
        self.pending = b""
        self.closed = threading.Event()
        self.missing_device = False
        self.start_fill = int(rate * 0.06)
        self.target_fill = int(rate * 0.07)
        self.lo_fill = int(rate * 0.035)
        self.hi_fill = int(rate * 0.13)
        self.max_fill = int(rate * 0.24)
        self.dc_offset = 0.0
        threading.Thread(target=self._run, daemon=True).start()

    def set_fmt(self, fmt):
        if fmt != self.fmt:
            self.fmt = fmt
            self.sample_bytes = 4 if fmt == "f32" else 2
            self.pending = b""

    @staticmethod
    def _soft_limit(samples):
        """Bộ giới hạn mềm C1 từ ngưỡng ±0.85: nguyên bản 100% dưới 0.85, không vỡ/rè sóng vuông khi tăng gain."""
        abs_s = np.abs(samples)
        over = abs_s > 0.85
        if np.any(over):
            samples[over] = np.sign(samples[over]) * (0.85 + 0.15 * np.tanh((abs_s[over] - 0.85) / 0.15))
        return samples

    def feed(self, data):
        if self.closed.is_set() or self.missing_device or not data:
            return
        # Nhận diện định dạng trực tiếp theo header 4 byte của từng gói (không bao giờ lệch codec khi đổi chế độ)
        if len(data) >= 4 and data[:4] == PKT_F32:
            raw = data[4:]
            usable = len(raw) & ~3
            if not usable:
                return
            samples = np.frombuffer(raw[:usable], dtype="<f4").copy()
        elif len(data) >= 8 and data[:4] == PKT_ADP:
            payload = data[4:]
            pred, idx, _pad = struct.unpack_from("<hBB", payload, 0)
            idx = max(0, min(88, idx))
            pcm16, _ = audioop.adpcm2lin(payload[4:], 2, (pred, idx))
            samples = np.frombuffer(pcm16, dtype="<i2").astype(np.float32) * (1.0 / 32768.0)
        elif self.fmt == "adpcm":
            if len(data) <= 4:
                return
            pred, idx, _pad = struct.unpack_from("<hBB", data, 0)
            idx = max(0, min(88, idx))
            pcm16, _ = audioop.adpcm2lin(data[4:], 2, (pred, idx))
            samples = np.frombuffer(pcm16, dtype="<i2").astype(np.float32) * (1.0 / 32768.0)
        else:
            self.pending += data
            usable = len(self.pending) - (len(self.pending) % self.sample_bytes)
            if not usable:
                return
            raw = self.pending[:usable]
            self.pending = self.pending[usable:]
            if self.fmt == "f32":
                samples = np.frombuffer(raw, dtype="<f4").copy()
            else:
                samples = np.frombuffer(raw, dtype="<i2").astype(np.float32) * (1.0 / 32768.0)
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
        frame = max(128, self.rate // 100)           # 10 ms mỗi nhịp phát
        wasapi_buf = max(frame * 8, int(self.rate * 0.12))  # bộ đệm WASAPI 120 ms tránh hụt mẫu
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
                         "mic_on_demand": False, "audio_mode": "auto",
                         "cf_mode": "off", "cf_token": "", "cf_domain": ""}
        self._load_settings()
        self.status = {"mic": ("idle", "Chưa kết nối"),
                       "speaker": ("idle", "Chưa kết nối")}
        self.mic_level = 0.0
        self.logs = collections.deque(maxlen=200)
        self.phones = {}            # id -> mô tả điện thoại đang kết nối
        self.sessions = {}          # id -> PhoneSession đang hoạt động
        self.phone_url = None
        self.hostname = socket.gethostname()
        self.stop_event = threading.Event()
        self.on_show = None
        self.tunnel = remote.CloudflareTunnel(self.log)
        self.public = remote.PublicIP()
        self._lock = threading.Lock()

    # ------------------------------------------------------------ trạng thái
    def log(self, msg):
        self.logs.append({"t": time.strftime("%H:%M:%S"), "msg": msg})

    def set_status(self, which, state, text):
        self.status[which] = (state, text)

    def links(self):
        out = []
        nets = network_interfaces()
        if nets["lan"]:
            self.phone_url = f"https://{nets['lan'][0]}:{PHONE_PORT}"
            out.append({"id": "lan", "label": "Wi-Fi", "url": f"{self.phone_url}/"})
        if nets["bluetooth"]:
            out.append({"id": "bluetooth", "label": "Bluetooth",
                        "url": f"https://{nets['bluetooth'][0]}:{PHONE_PORT}/"})
        if nets["usb"]:
            out.append({"id": "usb", "label": "USB",
                        "url": f"https://{nets['usb'][0]}:{PHONE_PORT}/"})
        t = self.tunnel.status()
        if t["state"] == "ok" and t["url"]:
            out.append({"id": "cloudflare", "label": "Cloudflare", "url": f"{t['url']}/"})
        if self.public.ip:
            out.append({"id": "public", "label": "IP công khai",
                        "url": f"https://{self.public.ip}:{PHONE_PORT}/"})
        return out

    def choose_fmt(self, peer, codecs):
        """Chọn codec tối ưu: Bluetooth PAN / Internet -> adpcm (0.58 Mbps); Wi-Fi/USB -> f32 (nguyên bản)."""
        if "adpcm" not in codecs:
            return "f32" if "f32" in codecs else "i16"
        mode = self.settings.get("audio_mode", "auto")
        if mode == "bluetooth":
            return "adpcm"
        if mode == "lossless":
            return "f32"
        # Tự động theo đường truyền
        if peer in ("127.0.0.1", "::1") or not is_private_ip(peer):
            return "adpcm"  # Cloudflare Tunnel hoặc IP công khai
        nets = network_interfaces()
        if any(is_same_subnet24(peer, bt_ip) for bt_ip in nets["bluetooth"]):
            return "adpcm"  # Bluetooth PAN
        return "f32"

    def state(self):
        speakers = speaker_names()
        nets = network_interfaces()
        safe = {k: v for k, v in self.settings.items() if k != "cf_token"}
        safe["cf_has_token"] = bool(self.settings.get("cf_token"))
        _, lb_warn = find_loopback_speaker(self.settings["loopback"], self.settings["mic_out"])
        active_codecs = [s.fmt for s in self.sessions.values()]
        bt_url = f"https://{nets['bluetooth'][0]}:{PHONE_PORT}/" if nets["bluetooth"] else None
        return {
            "links": self.links(),
            "tunnel": self.tunnel.status(),
            "public_ip": self.public.ip,
            "bluetooth": {"connected": bool(nets["bluetooth"]), "ips": nets["bluetooth"], "url": bt_url},
            "active_codec": active_codecs[0] if active_codecs else None,
            "autostart": remote.autostart_enabled(),
            "version": VERSION,
            "hostname": self.hostname,
            "phone_url": self.phone_url,
            "ips": nets["lan"] + nets["bluetooth"] + nets["usb"],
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
        mode_changed = "audio_mode" in patch
        if "cf_token" in patch and not str(patch["cf_token"]).strip():
            patch = {k: v for k, v in patch.items() if k != "cf_token"}  # để trống = giữ token cũ
        allowed = {"mic_out": str, "loopback": str, "gain": float, "mic_on_demand": bool,
                   "audio_mode": str, "cf_mode": str, "cf_token": str, "cf_domain": str}
        for k, typ in allowed.items():
            if k in patch:
                try:
                    self.settings[k] = typ(patch[k])
                except (TypeError, ValueError):
                    pass
        self.settings["gain"] = min(3.0, max(0.5, self.settings["gain"]))
        if self.settings["audio_mode"] not in ("auto", "lossless", "bluetooth"):
            self.settings["audio_mode"] = "auto"
        if self.settings["cf_mode"] not in ("off", "quick", "token"):
            self.settings["cf_mode"] = "off"
        self._save_settings()
        if tunnel_changed:
            self.apply_tunnel()
        if mode_changed and hasattr(self, "loop"):
            for sess in list(self.sessions.values()):
                new_fmt = self.choose_fmt(sess.peer, sess.codecs)
                asyncio.run_coroutine_threadsafe(sess.apply_fmt(new_fmt), self.loop)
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
        # Luôn tự động chọn đúng CABLE Input, loa thật, bật mic liên tục & tự chọn codec tối ưu (D-019)
        self.settings["mic_out"] = "CABLE Input"
        self.settings["loopback"] = "default"
        self.settings["mic_on_demand"] = False
        self.settings["audio_mode"] = "auto"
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
        self.apply_tunnel()

    def apply_tunnel(self):
        st = self.settings
        threading.Thread(target=self.tunnel.apply,
                         args=(st["cf_mode"], st.get("cf_token", ""), st.get("cf_domain", "")),
                         daemon=True).start()

    def shutdown(self):
        self.stop_event.set()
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

        async def api_open_bt(_request):
            if sys.platform == "win32":
                try:
                    os.startfile("ms-settings:bluetooth")
                except OSError:
                    pass
            return web.json_response({"ok": True})

        console_app.router.add_post("/api/show", api_show)
        console_app.router.add_post("/api/open-bt", api_open_bt)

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
        codecs = hello.get("codecs")
        if not isinstance(codecs, list) or not codecs:
            codecs = [hello.get("fmt", "i16")]
        fmt = self.choose_fmt(peer, codecs)
        spk_ch = 2 if hello.get("spk_ch") == 2 else 1
        pid = id(ws)
        device = str(hello.get("device", ""))[:40] or "Điện thoại"
        self.phones[pid] = {"ip": peer, "device": device, "mic": want_mic, "speaker": want_spk, "fmt": fmt}
        mode_lbl = "Bluetooth/ADPCM" if fmt == "adpcm" else "Nguyên bản Float32"
        self.log(f"{device} ({peer}) đã kết nối ({mode_lbl})")
        session = PhoneSession(self, ws, rate, want_mic, want_spk, device,
                               fmt=fmt, spk_ch=spk_ch, peer=peer, codecs=codecs)
        self.sessions[pid] = session
        try:
            await session.run()
        finally:
            self.sessions.pop(pid, None)
            self.phones.pop(pid, None)
            session.close()
            self.log(f"{device} ({peer}) đã ngắt")
            if not self.phones:
                self.set_status("mic", "idle", "Chưa kết nối")
                self.set_status("speaker", "idle", "Chưa kết nối")
                self.mic_level = 0.0
        return ws


class PhoneSession:
    """Điều phối một điện thoại: bật/tắt micro theo nhu cầu, gửi loa stereo (Float32 hoặc ADPCM Bluetooth)."""

    SILENCE = 0.0001       # -80 dBFS: giữ trọn cả đoạn nhạc nhỏ / đuôi âm thanh
    SPEAKER_HANG = 2.0     # giữ gửi thêm 2 giây sau khi hết tiếng

    def __init__(self, bridge, ws, rate, want_mic, want_spk, device, fmt="f32", spk_ch=2, peer="", codecs=None):
        self.bridge, self.ws, self.rate = bridge, ws, rate
        self.want_mic, self.want_spk, self.device = want_mic, want_spk, device
        self.fmt, self.spk_ch = fmt, spk_ch
        self.peer = peer
        self.codecs = list(codecs or [fmt])
        self.sink = None
        self.mic_on = None
        self.done = threading.Event()
        self._adpcm_l = None
        self._adpcm_r = None
        self._enc_lock = threading.Lock()

    def close(self):
        self.done.set()
        if self.sink:
            self.sink.close()

    async def send_cmd(self, **cmd):
        if not self.ws.closed:
            await self.ws.send_str(json.dumps(cmd))

    async def apply_fmt(self, new_fmt):
        if new_fmt == self.fmt:
            return
        with self._enc_lock:
            self.fmt = new_fmt
            self._adpcm_l = None
            self._adpcm_r = None
        if self.sink:
            self.sink.set_fmt(new_fmt)
        for p in self.bridge.phones.values():
            if p.get("ip") == self.peer:
                p["fmt"] = new_fmt
        await self.send_cmd(cmd="config", fmt=new_fmt, spk_ch=self.spk_ch)
        lbl = "Bluetooth/ADPCM" if new_fmt == "adpcm" else "Nguyên bản Float32"
        self.bridge.log(f"Đổi chế độ âm thanh sang {lbl}")

    async def run(self):
        from aiohttp import web
        await self.send_cmd(cmd="config", fmt=self.fmt, spk_ch=self.spk_ch)
        tasks = []
        if self.want_mic:
            self.sink = MicSink(self.bridge, self.rate, fmt=self.fmt)
            self.mic_on = True
            await self.send_cmd(cmd="mic", on=True)
            if not self.sink.missing_device:
                self.bridge.set_status("mic", "ok", "Đang dùng")
        else:
            self.bridge.set_status("mic", "idle", "Tắt")
        if self.want_spk:
            loop = asyncio.get_event_loop()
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
                        self.sink = MicSink(self.bridge, self.rate, fmt=self.fmt)
                    self.sink.feed(msg.data)
                    if not self.sink.missing_device and self.bridge.status["mic"][0] != "ok":
                        self.bridge.set_status("mic", "ok", "Đang dùng")
                elif msg.type == web.WSMsgType.TEXT:
                    try:
                        c = json.loads(msg.data)
                    except Exception:  # noqa: BLE001
                        c = {}
                    if c.get("cmd") == "mic_state":
                        on = bool(c.get("on"))
                        self.want_mic = on
                        if not on:
                            self.bridge.set_status("mic", "idle", "Tắt")
                            self.bridge.mic_level = 0.0
                        elif self.sink and not self.sink.missing_device:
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

    def _encode_speaker(self, data):
        if self.spk_ch == 2:
            if data.ndim == 1:
                arr = np.column_stack((data, data))
            elif data.shape[1] == 1:
                arr = np.repeat(data, 2, axis=1)
            else:
                arr = data[:, :2]
        else:
            arr = data.mean(axis=1) if data.ndim == 2 else data
        arr = np.clip(arr, -1.0, 1.0)
        with self._enc_lock:
            fmt = self.fmt
            if fmt == "adpcm":
                # Đảm bảo số khung chẵn cho IMA-ADPCM (2 mẫu/byte)
                n = len(arr) & ~1
                if n == 0:
                    return b""
                i16 = np.ascontiguousarray(arr[:n] * 32767.0, dtype="<i2")
                if self.spk_ch == 2:
                    pl, il = self._adpcm_l if self._adpcm_l else (0, 0)
                    pr, ir = self._adpcm_r if self._adpcm_r else (0, 0)
                    enc_l, self._adpcm_l = audioop.lin2adpcm(i16[:, 0].tobytes(), 2, self._adpcm_l)
                    enc_r, self._adpcm_r = audioop.lin2adpcm(i16[:, 1].tobytes(), 2, self._adpcm_r)
                    hdr = struct.pack("<hBBhBB", pl, il, 0, pr, ir, 0)
                    return PKT_ADP + hdr + enc_l + enc_r
                pl, il = self._adpcm_l if self._adpcm_l else (0, 0)
                enc, self._adpcm_l = audioop.lin2adpcm(i16.tobytes(), 2, self._adpcm_l)
                return PKT_ADP + struct.pack("<hBB", pl, il, 0) + enc
            if fmt == "f32":
                return PKT_F32 + np.ascontiguousarray(arr, dtype="<f4").tobytes()
            return np.ascontiguousarray(arr * 32767.0, dtype="<i2").tobytes()

    def _reset_adpcm(self):
        with self._enc_lock:
            self._adpcm_l = None
            self._adpcm_r = None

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
                            self._reset_adpcm()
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
