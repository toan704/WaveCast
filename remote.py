"""Truy cập từ xa và tích hợp Windows: Cloudflare Tunnel, IP công khai, khởi động cùng Windows."""

import os
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request

TUNNEL_ORIGIN_PORT = 55582  # cổng HTTP chỉ nghe 127.0.0.1, để cloudflared chuyển tiếp vào
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APP_NAME = "PhoneAudioBridge"


def _no_window():
    return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


# ------------------------------------------------------------- Cloudflare
def find_cloudflared():
    found = shutil.which("cloudflared")
    if found:
        return found
    for base in (os.environ.get("ProgramFiles(x86)"), os.environ.get("ProgramFiles"),
                 os.path.join(os.environ.get("LOCALAPPDATA", ""), "Programs")):
        if base:
            p = os.path.join(base, "cloudflared", "cloudflared.exe")
            if os.path.exists(p):
                return p
    return None


class CloudflareTunnel:
    """mode: "off" | "quick" (link trycloudflare.com tạm thời) | "token" (tên miền riêng)."""

    QUICK_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com")

    def __init__(self, log):
        self.log = log
        self.proc = None
        self.mode = "off"
        self.url = None
        self.state = "off"      # off | starting | ok | error
        self.text = "Tắt"
        self._lock = threading.Lock()

    def status(self):
        return {"mode": self.mode, "url": self.url, "state": self.state, "text": self.text,
                "installed": find_cloudflared() is not None}

    def apply(self, mode, token="", domain=""):
        with self._lock:
            self._stop()
            self.mode, self.url = mode, None
            if mode == "off":
                self.state, self.text = "off", "Tắt"
                return
            exe = find_cloudflared()
            if not exe:
                self.state, self.text = "error", "Chưa cài cloudflared"
                return
            origin = f"http://127.0.0.1:{TUNNEL_ORIGIN_PORT}"
            if mode == "quick":
                args = [exe, "tunnel", "--no-autoupdate", "--url", origin]
            else:
                if not token.strip():
                    self.state, self.text = "error", "Thiếu token tunnel"
                    return
                args = [exe, "tunnel", "--no-autoupdate", "run", "--token", token.strip()]
                d = domain.strip().rstrip("/")
                if d and not d.startswith("http"):
                    d = "https://" + d
                self.url = d or None
            try:
                self.proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                             text=True, encoding="utf-8", errors="replace",
                                             creationflags=_no_window())
            except OSError as e:
                self.state, self.text = "error", f"Không chạy được cloudflared: {e}"
                return
            self.state, self.text = "starting", "Đang kết nối"
            threading.Thread(target=self._read, args=(self.proc,), daemon=True).start()

    def _read(self, proc):
        for line in proc.stdout:
            if proc is not self.proc:
                return
            m = self.QUICK_RE.search(line)
            if m and self.mode == "quick":
                self.url = m.group(0)
                self.state, self.text = "ok", "Đang chạy"
                self.log(f"Cloudflare: {self.url}")
            elif "Registered tunnel connection" in line and self.mode == "token":
                self.state, self.text = "ok", "Đang chạy"
                self.log("Cloudflare: tunnel đã kết nối")
            elif ("ERR" in line or "error" in line.lower()) and self.state != "ok":
                if "Unauthorized" in line or "token" in line.lower():
                    self.state, self.text = "error", "Token không hợp lệ"
        if proc is self.proc and self.mode != "off":
            self.state, self.text = "error", "cloudflared đã dừng"

    def _stop(self):
        if self.proc and self.proc.poll() is None:
            try:
                self.proc.terminate()
                self.proc.wait(timeout=5)
            except Exception:  # noqa: BLE001
                try:
                    self.proc.kill()
                except Exception:  # noqa: BLE001
                    pass
        self.proc = None

    def stop(self):
        with self._lock:
            self._stop()


# ------------------------------------------------------------- IP công khai
class PublicIP:
    def __init__(self):
        self.ip = None
        threading.Thread(target=self._loop, daemon=True).start()

    def _loop(self):
        while True:
            for url in ("https://api.ipify.org", "https://ifconfig.me/ip"):
                try:
                    with urllib.request.urlopen(url, timeout=5) as r:
                        ip = r.read().decode().strip()
                    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
                        self.ip = ip
                        break
                except Exception:  # noqa: BLE001
                    continue
            time.sleep(600)


# ------------------------------------------------------------- khởi động cùng Windows
def _launch_command():
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}" --hidden'
    return f'"{sys.executable}" "{os.path.abspath(sys.argv[0])}" --hidden'


def autostart_enabled():
    if sys.platform != "win32":
        return None
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as k:
            winreg.QueryValueEx(k, APP_NAME)
        return True
    except OSError:
        return False


def set_autostart(on):
    if sys.platform != "win32":
        return False
    import winreg
    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0, winreg.KEY_SET_VALUE) as k:
        if on:
            winreg.SetValueEx(k, APP_NAME, 0, winreg.REG_SZ, _launch_command())
        else:
            try:
                winreg.DeleteValue(k, APP_NAME)
            except OSError:
                pass
    return True
