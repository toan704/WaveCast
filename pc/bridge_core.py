"""
Lõi của Phone Audio Bridge trên máy tính.

  * TCP 55555  : ứng dụng Android (micro 'M' và loa 'S').
  * UDP 55556  : trả lời điện thoại đang dò tìm máy tính trong mạng Wi-Fi.
  * HTTPS 55580: trang web cho iPhone / trình duyệt bất kỳ (WebSocket /ws).
  * adb reverse: chế độ USB cho Android.

Âm thanh micro (từ bất kỳ nguồn nào) được phát vào "CABLE Input" của
VB-Audio Virtual Cable. Âm thanh máy tính được thu bằng WASAPI loopback.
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
import subprocess
import sys
import threading
import time
import warnings

import numpy as np
import soundcard as sc

MAGIC = b"PAB1"
TCP_PORT = 55555
DISCOVERY_PORT = 55556
WEB_PORT = 55580

warnings.filterwarnings("ignore", message=".*discontinuity.*")


# --------------------------------------------------------------------- tiện ích
def com_init():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.ole32.CoInitializeEx(None, 0)
        except Exception:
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
            if not ip.startswith("127.") and not ip.startswith("169.254.") and ip not in ips:
                ips.append(ip)
    except OSError:
        pass
    return ips


def speaker_names():
    try:
        return [s.name for s in sc.all_speakers()]
    except Exception:
        return []


def find_speaker(name):
    if not name or name.lower() in ("default", "mặc định", "loa mặc định"):
        return sc.default_speaker()
    for spk in sc.all_speakers():
        if name.lower() in spk.name.lower():
            return spk
    return None


def has_vbcable():
    return any("cable input" in n.lower() for n in speaker_names())


def _no_window():
    return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


# ---------------------------------------------------------------- micro (đích)
class MicSink:
    """Nhận PCM int16 mono từ bất kỳ nguồn nào và phát vào micro ảo (CABLE Input)."""

    def __init__(self, bridge, rate, label):
        self.bridge = bridge
        self.rate = rate
        self.label = label
        self.cond = threading.Condition()
        self.chunks = collections.deque()
        self.queued = 0
        self.pending = b""
        self.closed = threading.Event()
        self.max_backlog = int(rate * 0.20)
        self.target_backlog = int(rate * 0.05)
        self.level = 0.0
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()
        return self

    def feed(self, data):
        if self.closed.is_set():
            return
        self.pending += data
        usable = len(self.pending) & ~1
        if not usable:
            return
        samples = np.frombuffer(self.pending[:usable], dtype="<i2").astype(np.float32)
        self.pending = self.pending[usable:]
        samples *= self.bridge.settings["gain"] / 32768.0
        peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
        self.level = max(min(1.0, peak), self.level * 0.85)
        self.bridge.mic_level = self.level
        with self.cond:
            self.chunks.append(samples)
            self.queued += len(samples)
            if self.queued > self.max_backlog:
                while self.queued > self.target_backlog and len(self.chunks) > 1:
                    self.queued -= len(self.chunks.popleft())
            self.cond.notify()

    def close(self):
        self.closed.set()
        with self.cond:
            self.cond.notify()

    def _run(self):
        com_init()
        name = self.bridge.settings["mic_out"]
        out = find_speaker(name)
        if out is None:
            self.bridge.log(f"Không tìm thấy '{name}'. Hãy cài VB-Audio Virtual Cable rồi khởi động lại máy.")
            self.bridge.set_status("mic", "error", "Thiếu VB-Cable (micro ảo)")
            self.closed.set()
            return
        try:
            with out.player(samplerate=self.rate, channels=out.channels) as player:
                while not self.closed.is_set():
                    with self.cond:
                        if not self.chunks:
                            self.cond.wait(0.1)
                        if not self.chunks:
                            continue
                        block = np.concatenate(list(self.chunks))
                        self.chunks.clear()
                        self.queued = 0
                    np.clip(block, -1.0, 1.0, out=block)
                    player.play(block)
        except Exception as e:  # noqa: BLE001
            self.bridge.log(f"Lỗi phát micro: {e!r}")
        finally:
            self.closed.set()


# ------------------------------------------------------------------- lõi chính
class Bridge:
    def __init__(self, on_event=None):
        self.on_event = on_event or (lambda kind, payload: None)
        self.settings = {"mic_out": "CABLE Input", "loopback": "default", "gain": 1.0}
        self.mic_level = 0.0
        self._mic_owner = None
        self._speaker_owner = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self.web_url = None
        self.adb = AdbManager(self)
        self.hostname = socket.gethostname()

    # sự kiện cho giao diện
    def log(self, msg):
        self.on_event("log", time.strftime("%H:%M:%S  ") + msg)

    def set_status(self, which, state, text):
        self.on_event("status", (which, state, text))

    # ---------------------------------------------------------------- khởi động
    def start(self):
        threading.Thread(target=self._tcp_server, daemon=True).start()
        threading.Thread(target=self._discovery_server, daemon=True).start()
        threading.Thread(target=self._web_server, daemon=True).start()
        self.set_status("mic", "idle", "Chờ điện thoại kết nối")
        self.set_status("speaker", "idle", "Chờ điện thoại kết nối")

    def shutdown(self):
        self._stop.set()
        self.adb.stop(kill_server=True)

    # ---------------------------------------------------- quản lý phiên micro/loa
    def claim(self, which, owner):
        with self._lock:
            if which == "mic":
                self._mic_owner = owner
            else:
                self._speaker_owner = owner

    def owns(self, which, owner):
        return (self._mic_owner if which == "mic" else self._speaker_owner) is owner

    def release(self, which, owner):
        with self._lock:
            if self.owns(which, owner):
                if which == "mic":
                    self._mic_owner = None
                    self.mic_level = 0.0
                else:
                    self._speaker_owner = None
                self.set_status(which, "idle", "Chờ điện thoại kết nối")

    def open_loopback(self, rate, block):
        name = self.settings["loopback"]
        spk = find_speaker(name)
        if spk is None:
            raise RuntimeError(f"không tìm thấy loa '{name}'")
        if "cable" in spk.name.lower():
            self.log("Cảnh báo: loa mặc định đang là VB-Cable, hãy đổi về loa thường trong Cài đặt âm thanh.")
        src = sc.get_microphone(id=str(spk.id), include_loopback=True)
        return spk, src.recorder(samplerate=rate, channels=src.channels, blocksize=block)

    # ------------------------------------------------------------- TCP (Android)
    def _tcp_server(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            srv.bind(("0.0.0.0", TCP_PORT))
        except OSError as e:
            self.log(f"Không mở được cổng {TCP_PORT}: {e}. Có thể chương trình đang chạy ở cửa sổ khác.")
            return
        srv.listen(8)
        srv.settimeout(1.0)
        while not self._stop.is_set():
            try:
                conn, addr = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            conn.settimeout(None)
            threading.Thread(target=self._tcp_client, args=(conn, addr), daemon=True).start()
        srv.close()

    def _tcp_client(self, conn, addr):
        com_init()
        source = "Android qua USB" if addr[0].startswith("127.") else f"Android ({addr[0]})"
        try:
            conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            conn.settimeout(10)
            header = b""
            while len(header) < 9:
                part = conn.recv(9 - len(header))
                if not part:
                    return
                header += part
            conn.settimeout(None)
            if header[:4] != MAGIC:
                return
            kind = header[4:5]
            rate = struct.unpack(">i", header[5:9])[0]
            if not 8000 <= rate <= 96000:
                return
            if kind == b"M":
                self._tcp_mic(conn, rate, source)
            elif kind == b"S":
                self._tcp_speaker(conn, rate, source)
        except OSError:
            pass
        except Exception as e:  # noqa: BLE001
            self.log(f"Lỗi kết nối {source}: {e!r}")
        finally:
            try:
                conn.close()
            except OSError:
                pass

    def _tcp_mic(self, conn, rate, source):
        owner = object()
        self.claim("mic", owner)
        sink = MicSink(self, rate, source).start()
        self.set_status("mic", "ok", f"{source}, {rate // 1000} kHz")
        self.log(f"Micro: {source} đã kết nối")
        try:
            while self.owns("mic", owner) and not sink.closed.is_set():
                data = conn.recv(8192)
                if not data:
                    break
                sink.feed(data)
        finally:
            sink.close()
            self.release("mic", owner)
            self.log(f"Micro: {source} đã ngắt")

    def _tcp_speaker(self, conn, rate, source):
        owner = object()
        self.claim("speaker", owner)
        block = rate // 100
        try:
            spk, recorder = self.open_loopback(rate, block)
        except Exception as e:  # noqa: BLE001
            self.set_status("speaker", "error", str(e))
            return
        self.set_status("speaker", "ok", f"{source}, phát từ {spk.name[:28]}")
        self.log(f"Loa: {source} đã kết nối")
        try:
            with recorder as rec:
                while self.owns("speaker", owner):
                    data = rec.record(numframes=block)
                    mono = data.mean(axis=1) if data.ndim == 2 else data
                    conn.sendall((np.clip(mono, -1.0, 1.0) * 32767.0).astype("<i2").tobytes())
        finally:
            self.release("speaker", owner)
            self.log(f"Loa: {source} đã ngắt")

    # ----------------------------------------------------- dò tìm trong mạng LAN
    def _discovery_server(self):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind(("0.0.0.0", DISCOVERY_PORT))
        except OSError as e:
            self.log(f"Không mở được cổng dò tìm {DISCOVERY_PORT}: {e}")
            return
        sock.settimeout(1.0)
        reply = ("PAB1!" + self.hostname).encode("utf-8")
        while not self._stop.is_set():
            try:
                data, addr = sock.recvfrom(64)
            except socket.timeout:
                continue
            except OSError:
                continue
            if data.startswith(b"PAB1?"):
                try:
                    sock.sendto(reply, addr)
                except OSError:
                    pass

    # --------------------------------------------------------- Web (iPhone ...)
    def _web_server(self):
        try:
            from aiohttp import web
        except ImportError:
            self.log("Thiếu thư viện aiohttp nên chế độ Web chưa chạy.")
            return
        try:
            ssl_ctx = make_ssl_context()
        except Exception as e:  # noqa: BLE001
            self.log(f"Không tạo được chứng chỉ HTTPS: {e!r}")
            return

        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        bridge = self

        static_files = {
            "": (("web", "index.html"), "text/html"),
            "tokens.css": (("web", "tokens.css"), "text/css"),
            "states.css": (("web", "states.css"), "text/css"),
            "kit.css": (("web", "kit.css"), "text/css"),
            "icon.png": (("assets", "icon.png"), "image/png"),
        }

        async def static(request):
            entry = static_files.get(request.match_info.get("name", ""))
            if entry is None:
                raise web.HTTPNotFound()
            parts, ctype = entry
            with open(resource_path(*parts), "rb") as f:
                body = f.read()
            return web.Response(body=body, content_type=ctype,
                                charset="utf-8" if ctype.startswith("text/") else None,
                                headers={"Cache-Control": "no-store"})

        async def ws_handler(request):
            ws = web.WebSocketResponse(heartbeat=15, max_msg_size=1 << 20)
            await ws.prepare(request)
            peer = request.remote or "?"
            try:
                first = await ws.receive(timeout=15)
                if first.type != web.WSMsgType.TEXT:
                    return ws
                hello = json.loads(first.data)
                kind = hello.get("type")
                rate = int(hello.get("rate", 48000))
                if not 8000 <= rate <= 96000:
                    return ws
                source = f"Trình duyệt ({peer})"
                if kind == "mic":
                    await bridge._web_mic(ws, rate, source)
                elif kind == "speaker":
                    await bridge._web_speaker(ws, rate, source, loop)
            except Exception:  # noqa: BLE001
                pass
            return ws

        app = web.Application()
        app.router.add_get("/ws", ws_handler)
        app.router.add_get("/", static)
        app.router.add_get("/{name}", static)
        runner = web.AppRunner(app, access_log=None)
        loop.run_until_complete(runner.setup())
        site = web.TCPSite(runner, "0.0.0.0", WEB_PORT, ssl_context=ssl_ctx)
        try:
            loop.run_until_complete(site.start())
        except OSError as e:
            self.log(f"Không mở được cổng web {WEB_PORT}: {e}")
            return
        ips = local_ips()
        self.web_url = f"https://{ips[0]}:{WEB_PORT}" if ips else None
        self.on_event("web", self.web_url)
        loop.run_forever()

    async def _web_mic(self, ws, rate, source):
        from aiohttp import web
        owner = object()
        self.claim("mic", owner)
        sink = MicSink(self, rate, source).start()
        self.set_status("mic", "ok", f"{source}, {rate // 1000} kHz")
        self.log(f"Micro: {source} đã kết nối")
        try:
            async for msg in ws:
                if not self.owns("mic", owner) or sink.closed.is_set():
                    break
                if msg.type == web.WSMsgType.BINARY:
                    sink.feed(msg.data)
                elif msg.type in (web.WSMsgType.CLOSE, web.WSMsgType.ERROR):
                    break
        finally:
            sink.close()
            self.release("mic", owner)
            self.log(f"Micro: {source} đã ngắt")

    async def _web_speaker(self, ws, rate, source, loop):
        owner = object()
        self.claim("speaker", owner)
        block = rate // 50  # 20 ms
        try:
            spk, recorder = self.open_loopback(rate, block)
        except Exception as e:  # noqa: BLE001
            self.set_status("speaker", "error", str(e))
            return
        self.set_status("speaker", "ok", f"{source}, phát từ {spk.name[:28]}")
        self.log(f"Loa: {source} đã kết nối")
        done = threading.Event()

        def pump():
            com_init()
            try:
                with recorder as rec:
                    while not done.is_set() and self.owns("speaker", owner) and not ws.closed:
                        data = rec.record(numframes=block)
                        mono = data.mean(axis=1) if data.ndim == 2 else data
                        pcm = (np.clip(mono, -1.0, 1.0) * 32767.0).astype("<i2").tobytes()
                        fut = asyncio.run_coroutine_threadsafe(ws.send_bytes(pcm), loop)
                        fut.result(timeout=5)
            except Exception:  # noqa: BLE001
                pass
            finally:
                done.set()

        threading.Thread(target=pump, daemon=True).start()
        try:
            async for _msg in ws:  # giữ kết nối, chờ trình duyệt đóng
                if done.is_set():
                    break
        finally:
            done.set()
            self.release("speaker", owner)
            self.log(f"Loa: {source} đã ngắt")


# ------------------------------------------------------------- chứng chỉ HTTPS
def make_ssl_context():
    cert_path = os.path.join(data_dir(), "cert.pem")
    key_path = os.path.join(data_dir(), "key.pem")
    ips = local_ips()
    need_new = not (os.path.exists(cert_path) and os.path.exists(key_path))
    if not need_new:
        try:
            from cryptography import x509
            with open(cert_path, "rb") as f:
                cert = x509.load_pem_x509_certificate(f.read())
            san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
            have = {str(ip) for ip in san.get_values_for_type(x509.IPAddress)}
            if not set(ips) <= have:
                need_new = True  # IP đổi -> tạo lại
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


# ------------------------------------------------------------------ USB (adb)
class AdbManager:
    """Giữ 'adb reverse' cho mọi điện thoại Android cắm USB khi bật chế độ USB."""

    def __init__(self, bridge):
        self.bridge = bridge
        self.enabled = False
        self.thread = None
        self.reversed = set()
        self.state = ("off", "Chế độ USB đang tắt")

    def adb_path(self):
        candidates = [resource_path("adb", "adb.exe"), resource_path("platform-tools", "adb.exe")]
        for c in candidates:
            if os.path.exists(c):
                return c
        return "adb"

    def _run(self, *args, timeout=10):
        return subprocess.run([self.adb_path(), *args], capture_output=True, text=True,
                              timeout=timeout, creationflags=_no_window())

    def set_enabled(self, on):
        self.enabled = on
        if on and (self.thread is None or not self.thread.is_alive()):
            self.thread = threading.Thread(target=self._loop, daemon=True)
            self.thread.start()
        if not on:
            self._publish("off", "Chế độ USB đang tắt")

    def _publish(self, state, text):
        self.state = (state, text)
        self.bridge.on_event("usb", self.state)

    def _loop(self):
        try:
            self._run("start-server", timeout=20)
        except FileNotFoundError:
            self._publish("error", "Không tìm thấy adb.exe")
            self.enabled = False
            return
        except Exception as e:  # noqa: BLE001
            self._publish("error", f"Lỗi adb: {e}")
        while self.enabled:
            try:
                out = self._run("devices", "-l").stdout
                ready, unauthorized = [], []
                for line in out.splitlines()[1:]:
                    parts = line.split()
                    if len(parts) < 2:
                        continue
                    serial, status = parts[0], parts[1]
                    model = next((p.split(":", 1)[1] for p in parts if p.startswith("model:")), serial)
                    if status == "device":
                        ready.append((serial, model.replace("_", " ")))
                    elif status == "unauthorized":
                        unauthorized.append(serial)
                for serial, _model in ready:
                    if serial not in self.reversed:
                        r = self._run("-s", serial, "reverse", f"tcp:{TCP_PORT}", f"tcp:{TCP_PORT}")
                        if r.returncode == 0:
                            self.reversed.add(serial)
                            self.bridge.log(f"USB: đã nối với {serial}")
                self.reversed &= {s for s, _ in ready}
                if ready:
                    self._publish("ok", "Đã kết nối: " + ", ".join(m for _, m in ready))
                elif unauthorized:
                    self._publish("warn", "Hãy bấm “Cho phép gỡ lỗi USB” trên điện thoại")
                else:
                    self._publish("idle", "Chưa thấy điện thoại: cắm cáp và bật Gỡ lỗi USB")
            except Exception as e:  # noqa: BLE001
                self._publish("error", f"Lỗi adb: {e}")
            for _ in range(20):
                if not self.enabled:
                    break
                time.sleep(0.1)

    def stop(self, kill_server=False):
        self.enabled = False
        if kill_server:
            try:
                self._run("kill-server", timeout=5)
            except Exception:  # noqa: BLE001
                pass
