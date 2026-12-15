"""Phone Audio Bridge - ứng dụng Windows.

  * Cửa sổ ứng dụng riêng (WebView2) hiển thị bảng điều khiển.
  * Đóng cửa sổ = ẩn xuống khay hệ thống, chương trình vẫn chạy nền.
  * --hidden: khởi động ẩn (dùng khi khởi động cùng Windows).
"""

import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request

sys.coinit_flags = 0  # COM đa luồng, dùng chung cho soundcard và pycaw

import bridge_core as core  # noqa: E402

CONSOLE_URL = f"http://127.0.0.1:{core.CONSOLE_PORT}/"
SHOW_URL = CONSOLE_URL + "api/show"


def already_running():
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", core.CONSOLE_PORT)) == 0


class App:
    def __init__(self, bridge, hidden):
        self.bridge = bridge
        self.hidden = hidden
        self.window = None
        self.quitting = False
        bridge.on_show = self.show

    # ---------------------------------------------------------------- cửa sổ
    def show(self):
        if self.window is not None:
            try:
                self.window.show()
                self.window.restore()
                return
            except Exception:  # noqa: BLE001
                pass
        open_fallback_window()

    def quit(self):
        self.quitting = True
        self.bridge.shutdown()
        try:
            if self.window is not None:
                self.window.destroy()
        finally:
            os._exit(0)

    def _on_closing(self):
        if self.quitting:
            return True
        self.window.hide()   # đóng = ẩn xuống khay, vẫn chạy nền
        return False

    # ------------------------------------------------------------ khay hệ thống
    def start_tray(self):
        try:
            import pystray
            from PIL import Image
        except Exception:  # noqa: BLE001
            return
        menu = pystray.Menu(pystray.MenuItem("Mở Phone Audio Bridge", lambda *_: self.show(), default=True),
                            pystray.MenuItem("Thoát", lambda *_: self.quit()))
        icon = pystray.Icon("PhoneAudioBridge", Image.open(core.resource_path("assets", "icon.png")),
                            "Phone Audio Bridge", menu)
        icon.run_detached()

    def run(self):
        self.start_tray()
        try:
            import webview
            self.window = webview.create_window("Phone Audio Bridge", CONSOLE_URL, width=1180, height=780,
                                                min_size=(900, 600), hidden=self.hidden,
                                                background_color="#F8F9FA")
            self.window.events.closing += self._on_closing
            webview.start(gui="edgechromium", private_mode=False,
                          storage_path=os.path.join(core.data_dir(), "webview"))
        except Exception:  # noqa: BLE001
            # Không có WebView2: dùng cửa sổ ứng dụng của Edge, vẫn chạy nền ở khay
            self.window = None
            if not self.hidden:
                open_fallback_window()
            while True:
                time.sleep(3600)


def open_fallback_window():
    for exe in (r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
                r"C:\Program Files\Microsoft\Edge\Application\msedge.exe"):
        if os.path.exists(exe):
            subprocess.Popen([exe, f"--app={CONSOLE_URL}", "--window-size=1180,780"])
            return
    import webbrowser
    webbrowser.open(CONSOLE_URL)


def main():
    hidden = "--hidden" in sys.argv
    if already_running():
        # Đã chạy: bảo bản đang chạy hiện cửa sổ lên
        try:
            urllib.request.urlopen(urllib.request.Request(SHOW_URL, method="POST"), timeout=2)
        except Exception:  # noqa: BLE001
            open_fallback_window()
        return
    core.com_init()
    bridge = core.Bridge()
    bridge.start()
    if "--no-gui" in sys.argv:
        while True:
            time.sleep(3600)
    App(bridge, hidden).run()


if __name__ == "__main__":
    main()
