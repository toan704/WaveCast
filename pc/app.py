"""Phone Audio Bridge - cửa sổ chương trình trên máy tính.

Kiểu dáng theo AI Pro Design: token chung với pc/web/tokens.css (DECISIONS D-008, D-009).
"""

import json
import os
import queue
import sys
import time
import tkinter as tk
import webbrowser
from tkinter import ttk

from PIL import Image, ImageDraw, ImageTk

import bridge_core as core

# ------------------------------------------------------------------ token
BG = "#ffffff"
SURFACE_SOFT = "#f6f8fb"
TEXT = "#0f172a"
TEXT_2 = "#475569"
MUTED = "#94a3b8"
BORDER = "#e6e9ee"
BRAND = "#2563eb"
BRAND_SOFT = "#eef3ff"
ST = {"ok": "#16a34a", "wait": "#b45309", "warn": "#b45309", "error": "#b91c1c", "idle": TEXT_2, "off": TEXT_2}
H_CTRL = 36
GAP = 12
PAD_CARD = 16
T_BASE = 180  # ms
FONT = "Segoe UI" if sys.platform == "win32" else "DejaVu Sans"
FS_BODY, FS_TITLE, FS_SMALL = 10, 13, 9   # pt (~13px, 17px, 12px)

DEFAULT_LOOPBACK = "Loa mặc định của Windows"
TABS = [("wifi", "Android Wi-Fi"), ("usb", "Android USB"), ("web", "iPhone Web")]


def ease_apple(t):
    """Xấp xỉ cubic-bezier(.2,.9,.25,1): nhanh lúc đầu, dừng gọn, không nảy."""
    return 1 - (1 - t) ** 3


def settings_path():
    return os.path.join(core.data_dir(), "settings.json")


def load_settings():
    try:
        with open(settings_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:  # noqa: BLE001
        return {}


def save_settings(data):
    try:
        with open(settings_path(), "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception:  # noqa: BLE001
        pass


def make_icon(kind, color, size=16):
    """Icon nét dùng chung, vẽ ở 4x rồi thu nhỏ cho mịn (cùng bộ với web/Android)."""
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    k = s / 24
    w = max(1, int(2 * k))

    def P(x, y):
        return (x * k, y * k)

    if kind == "copy":
        d.rounded_rectangle([*P(8, 8), *P(20, 20)], radius=2 * k, outline=color, width=w)
        d.line([P(4, 16), P(4, 4), P(16, 4)], fill=color, width=w, joint="curve")
    elif kind == "download":
        d.line([P(12, 4), P(12, 15)], fill=color, width=w)
        d.line([P(7, 10), P(12, 15), P(17, 10)], fill=color, width=w, joint="curve")
        d.line([P(5, 20), P(19, 20)], fill=color, width=w)
    elif kind == "open":
        d.line([P(10, 4), P(20, 4), P(20, 14)], fill=color, width=w, joint="curve")
        d.line([P(20, 4), P(10, 14)], fill=color, width=w)
        d.line([P(16, 20), P(4, 20), P(4, 8)], fill=color, width=w, joint="curve")
    return ImageTk.PhotoImage(img.resize((size, size), Image.LANCZOS))


class Segmented(tk.Canvas):
    """Nhóm tab có chỉ báo trượt dùng chung (luật C4): nền brand-soft trượt 180 ms."""

    def __init__(self, parent, items, on_change):
        super().__init__(parent, height=H_CTRL, bg=SURFACE_SOFT, highlightthickness=1,
                         highlightbackground=BORDER, bd=0, cursor="hand2")
        self.items = items
        self.on_change = on_change
        self.index = 0
        self.x = 0.0
        self.anim = None
        self.bind("<Configure>", lambda _e: self.resize_fix())
        self.bind("<Button-1>", self.click)

    def seg_w(self):
        return max(1, self.winfo_width()) / len(self.items)

    def redraw(self):
        self.delete("all")
        w, h = self.seg_w(), self.winfo_height()
        self.create_rectangle(self.x + 3, 3, self.x + w - 3, h - 3, fill=BRAND_SOFT, outline="", tags="ind")
        for i, (_k, label) in enumerate(self.items):
            sel = i == self.index
            self.create_text(i * w + w / 2, h / 2, text=label, fill=BRAND if sel else TEXT_2,
                             font=(FONT, FS_BODY, "bold"))

    def select(self, index, animate=True):
        self.index = index
        target = index * self.seg_w()
        if self.anim:
            self.after_cancel(self.anim)
            self.anim = None
        if not animate or self.winfo_width() <= 1:
            self.x = target
            self.redraw()
            return
        start, t0 = self.x, time.perf_counter()

        def step():
            t = min(1.0, (time.perf_counter() - t0) * 1000 / T_BASE)
            self.x = start + (target - start) * ease_apple(t)
            self.redraw()
            self.anim = self.after(12, step) if t < 1 else None

        step()

    def click(self, event):
        i = int(event.x // self.seg_w())
        if 0 <= i < len(self.items) and i != self.index:
            self.select(i)
            self.on_change(self.items[i][0])

    def resize_fix(self):
        if self.anim is None:
            self.x = self.index * self.seg_w()
        self.redraw()


class App:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.bridge = core.Bridge(on_event=lambda k, p: self.events.put((k, p)))
        self.prefs = load_settings()
        self.web_url = None
        self.qr_image = None
        self.mic_ok_text = None
        self.icons = {}

        root.title("Phone Audio Bridge")
        root.configure(bg=BG)
        root.geometry("940x600")
        root.minsize(860, 540)
        self._set_icon()
        self._style()

        outer = tk.Frame(root, bg=BG)
        outer.pack(fill="both", expand=True, padx=18, pady=16)
        self._header(outer)
        cols = tk.Frame(outer, bg=BG)
        cols.pack(fill="both", expand=True)
        cols.grid_columnconfigure(0, weight=1, uniform="c")
        cols.grid_columnconfigure(1, weight=1, uniform="c")
        cols.grid_rowconfigure(0, weight=1)
        left = tk.Frame(cols, bg=BG)
        right = tk.Frame(cols, bg=BG)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, GAP // 2))
        right.grid(row=0, column=1, sticky="nsew", padx=(GAP // 2, 0))
        self._connection_card(left)
        self._status_card(left)
        self._vbcable_bar(right)
        self._settings_card(right)
        self._log_card(right)

        self.bridge.settings.update({
            "mic_out": self.prefs.get("mic_out", "CABLE Input"),
            "loopback": self.prefs.get("loopback", "default"),
            "gain": float(self.prefs.get("gain", 1.0)),
        })
        self.bridge.start()
        keys = [k for k, _ in TABS]
        start_tab = self.prefs.get("tab", "wifi")
        self.seg.select(keys.index(start_tab) if start_tab in keys else 0, animate=False)
        self.show_tab(keys[self.seg.index])
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        root.after(100, self.pump)

    # ------------------------------------------------------------------ kit
    def _set_icon(self):
        try:
            if sys.platform == "win32":
                self.root.iconbitmap(core.resource_path("assets", "icon.ico"))
            else:
                self._icon_photo = tk.PhotoImage(file=core.resource_path("assets", "icon.png"))
                self.root.iconphoto(True, self._icon_photo)
        except Exception:  # noqa: BLE001
            pass

    def _style(self):
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        st.configure("TCombobox", padding=7, fieldbackground=BG, background=BG, foreground=TEXT,
                     bordercolor=BORDER, lightcolor=BORDER, darkcolor=BORDER, arrowcolor=TEXT_2)
        st.map("TCombobox", fieldbackground=[("readonly", BG)], bordercolor=[("focus", BORDER), ("active", BORDER)],
               lightcolor=[("focus", BORDER)], darkcolor=[("focus", BORDER)],
               background=[("pressed", SURFACE_SOFT), ("active", SURFACE_SOFT), ("readonly", BG)],
               arrowcolor=[("disabled", MUTED), ("readonly", TEXT_2)],
               selectbackground=[("readonly", BG)], selectforeground=[("readonly", TEXT)])
        st.configure("Horizontal.TScale", background=BRAND, troughcolor=SURFACE_SOFT, bordercolor=BORDER,
                     lightcolor=BRAND, darkcolor=BRAND, gripcount=0, sliderthickness=14)
        st.map("Horizontal.TScale", background=[("active", BRAND), ("pressed", BRAND)])

    def card(self, parent, title, expand=False):
        frame = tk.Frame(parent, bg=BG, highlightthickness=1, highlightbackground=BORDER)
        frame.pack(fill="both" if expand else "x", expand=expand, pady=(0, GAP))
        inner = tk.Frame(frame, bg=BG)
        inner.pack(fill="both", expand=True, padx=PAD_CARD, pady=(12, 14))
        tk.Label(inner, text=title, bg=BG, fg=TEXT_2, font=(FONT, FS_SMALL, "bold")).pack(anchor="w", pady=(0, 8))
        return inner

    def label(self, parent, text="", size=FS_BODY, color=TEXT, bold=False, bg=BG, **kw):
        return tk.Label(parent, text=text, bg=bg, fg=color, font=(FONT, size, "bold" if bold else "normal"), **kw)

    def ctl(self, parent, text, icon, command, primary=False):
        """Control chuẩn: icon + 1-2 chữ, cao H_CTRL; hover nền nhạt, không viền đen/đỏ."""
        fg = "#ffffff" if primary else TEXT_2
        bg = BRAND if primary else BG
        key = f"{icon}-{fg}"
        if key not in self.icons:
            self.icons[key] = make_icon(icon, fg)
        holder = tk.Frame(parent, bg=BRAND if primary else BORDER, height=H_CTRL)
        holder.pack_propagate(False)
        b = tk.Label(holder, text=" " + text, image=self.icons[key], compound="left", bg=bg, fg=fg,
                     font=(FONT, FS_BODY, "bold"), padx=12, cursor="hand2")
        b.pack(fill="both", expand=True, padx=1, pady=1)
        hover = BRAND if primary else SURFACE_SOFT
        b.bind("<Enter>", lambda _e: b.configure(bg=hover))
        b.bind("<Leave>", lambda _e: b.configure(bg=bg))
        b.bind("<Button-1>", lambda _e: command())
        holder.configure(width=b.winfo_reqwidth() + 2)
        return holder

    # ---------------------------------------------------------------- dựng
    def _header(self, parent):
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=(0, 16))
        try:
            img = Image.open(core.resource_path("assets", "icon.png")).resize((40, 40), Image.LANCZOS)
            self.header_icon = ImageTk.PhotoImage(img)
            tk.Label(row, image=self.header_icon, bg=BG).pack(side="left")
        except Exception:  # noqa: BLE001
            pass
        col = tk.Frame(row, bg=BG)
        col.pack(side="left", padx=GAP)
        self.label(col, "Phone Audio Bridge", FS_TITLE, bold=True).pack(anchor="w")
        self.label(col, "Biến điện thoại thành micro và loa cho máy tính", FS_SMALL, TEXT_2).pack(anchor="w")

    def _vbcable_bar(self, parent):
        if core.has_vbcable():
            return
        inner = self.card(parent, "Cần cài micro ảo")
        self.label(inner, "Cài VB-Audio Virtual Cable để Meet, Zalo, Teams nhận tiếng từ điện thoại. "
                          "Cài xong hãy khởi động lại máy.", FS_SMALL, ST["wait"], wraplength=380,
                   justify="left").pack(anchor="w", pady=(0, 8))
        self.ctl(inner, "Tải VB-Cable", "download",
                 lambda: webbrowser.open("https://vb-audio.com/Cable/")).pack(anchor="w")

    def _connection_card(self, parent):
        inner = self.card(parent, "Cách kết nối")
        self.seg = Segmented(inner, TABS, self.show_tab)
        self.seg.pack(fill="x")
        self.tab_body = tk.Frame(inner, bg=BG)
        self.tab_body.pack(fill="x", pady=(GAP, 0))
        self.panels = {"wifi": self._wifi_panel(), "usb": self._usb_panel(), "web": self._web_panel()}

    def _wifi_panel(self):
        p = tk.Frame(self.tab_body, bg=BG)
        self.label(p, "Mở ứng dụng trên Android, chọn Wi-Fi rồi bấm Tìm. "
                      "Điện thoại và máy tính phải dùng chung một mạng Wi-Fi.",
                   FS_SMALL, TEXT_2, wraplength=380, justify="left").pack(anchor="w")
        grid = tk.Frame(p, bg=BG)
        grid.pack(fill="x", pady=(10, 0))
        self.label(grid, "Tên máy", FS_SMALL, TEXT_2).grid(row=0, column=0, sticky="w")
        self.label(grid, self.bridge.hostname, FS_BODY, bold=True).grid(row=0, column=1, sticky="w", padx=12)
        self.label(grid, "Địa chỉ IP", FS_SMALL, TEXT_2).grid(row=1, column=0, sticky="w", pady=(4, 0))
        ips = core.local_ips()
        self.label(grid, ", ".join(ips) if ips else "Chưa có mạng", 12, BRAND, bold=True).grid(
            row=1, column=1, sticky="w", padx=12, pady=(4, 0))
        return p

    def _usb_panel(self):
        p = tk.Frame(self.tab_body, bg=BG)
        self.usb_text = self.label(p, "Đang khởi động", FS_BODY, bold=True)
        self.usb_text.pack(anchor="w")
        self.label(p, "1. Bật Gỡ lỗi USB trên điện thoại (Tùy chọn nhà phát triển).\n"
                      "2. Cắm cáp, chọn Cho phép khi điện thoại hỏi.\n"
                      "3. Trong ứng dụng Android chọn USB rồi bấm Bắt đầu.",
                   FS_SMALL, TEXT_2, justify="left").pack(anchor="w", pady=(8, 0))
        return p

    def _web_panel(self):
        p = tk.Frame(self.tab_body, bg=BG)
        self.qr_label = tk.Label(p, bg=BG)
        self.qr_label.pack(side="left", padx=(0, 14), anchor="n")
        col = tk.Frame(p, bg=BG)
        col.pack(side="left", fill="both", expand=True)
        self.label(col, "Quét mã bằng Camera của iPhone hoặc mở link:", FS_SMALL, TEXT_2).pack(anchor="w")
        self.web_link = self.label(col, "Đang khởi động", 11, BRAND, bold=True)
        self.web_link.pack(anchor="w", pady=(4, 8))
        btns = tk.Frame(col, bg=BG)
        btns.pack(anchor="w")
        self.ctl(btns, "Sao chép", "copy", self.copy_link).pack(side="left")
        self.ctl(btns, "Mở thử", "open", lambda: self.web_url and webbrowser.open(self.web_url)).pack(
            side="left", padx=(8, 0))
        self.label(col, "Lần đầu Safari báo kết nối không riêng tư: chọn Hiển thị chi tiết, "
                        "rồi Truy cập trang web này. Dùng chung Wi-Fi với máy tính.",
                   FS_SMALL, TEXT_2, wraplength=270, justify="left").pack(anchor="w", pady=(10, 0))
        return p

    def _status_card(self, parent):
        inner = self.card(parent, "Trạng thái")
        self.status_rows = {}
        for key, title in (("mic", "Micro"), ("speaker", "Loa")):
            row = tk.Frame(inner, bg=BG)
            row.pack(fill="x", pady=2)
            self.label(row, title, FS_BODY, bold=True, width=7, anchor="w").pack(side="left")
            t = self.label(row, "Chờ điện thoại kết nối", FS_BODY, TEXT_2, anchor="w")
            t.pack(side="left", fill="x", expand=True)
            self.status_rows[key] = t

    def _settings_card(self, parent):
        inner = self.card(parent, "Cài đặt âm thanh")
        speakers = core.speaker_names()

        self.label(inner, "Micro ảo nhận tiếng điện thoại", FS_SMALL, TEXT_2).pack(anchor="w")
        self.mic_out = ttk.Combobox(inner, state="readonly", values=speakers, font=(FONT, FS_BODY))
        current = self.prefs.get("mic_out", "CABLE Input")
        self.mic_out.set(next((s for s in speakers if current.lower() in s.lower()), current))
        self.mic_out.pack(fill="x", pady=(2, 8))
        self.mic_out.bind("<<ComboboxSelected>>", lambda _e: self.apply_settings())

        self.label(inner, "Âm thanh gửi sang loa điện thoại", FS_SMALL, TEXT_2).pack(anchor="w")
        self.loopback = ttk.Combobox(inner, state="readonly", values=[DEFAULT_LOOPBACK] + speakers,
                                     font=(FONT, FS_BODY))
        lb = self.prefs.get("loopback", "default")
        self.loopback.set(DEFAULT_LOOPBACK if lb == "default" else lb)
        self.loopback.pack(fill="x", pady=(2, 8))
        self.loopback.bind("<<ComboboxSelected>>", lambda _e: self.apply_settings())

        row = tk.Frame(inner, bg=BG)
        row.pack(fill="x")
        self.label(row, "Độ lớn micro", FS_SMALL, TEXT_2).pack(side="left")
        self.gain_text = self.label(row, "", FS_SMALL, bold=True)
        self.gain_text.pack(side="right")
        self.gain = tk.DoubleVar(value=float(self.prefs.get("gain", 1.0)))
        ttk.Scale(inner, from_=0.5, to=3.0, variable=self.gain, takefocus=0,
                  command=lambda _v: self.apply_settings()).pack(fill="x", pady=(2, 0))
        self.gain_text.configure(text=f"{self.gain.get():.1f}x")
        self.label(inner, "Trong Meet, Zalo, Teams hãy chọn micro CABLE Output (VB-Audio Virtual Cable).",
                   FS_SMALL, TEXT_2, wraplength=380, justify="left").pack(anchor="w", pady=(8, 0))

    def _log_card(self, parent):
        inner = self.card(parent, "Nhật ký", expand=True)
        self.log_box = tk.Text(inner, height=3, bg=SURFACE_SOFT, fg=TEXT_2, relief="flat", font=(FONT, FS_SMALL),
                               wrap="word", state="disabled", highlightthickness=0, padx=8, pady=6)
        self.log_box.pack(fill="both", expand=True)

    # -------------------------------------------------------------- hành vi
    def show_tab(self, key):
        for k, panel in self.panels.items():
            if k == key:
                panel.pack(fill="x")
            else:
                panel.pack_forget()
        self.bridge.adb.set_enabled(key == "usb")
        self.prefs["tab"] = key
        save_settings(self.prefs)

    def apply_settings(self):
        lb = self.loopback.get()
        self.bridge.settings.update({
            "mic_out": self.mic_out.get() or "CABLE Input",
            "loopback": "default" if lb == DEFAULT_LOOPBACK else lb,
            "gain": round(self.gain.get(), 2),
        })
        self.gain_text.configure(text=f"{self.gain.get():.1f}x")
        self.prefs.update(self.bridge.settings)
        save_settings(self.prefs)

    def copy_link(self):
        if self.web_url:
            self.root.clipboard_clear()
            self.root.clipboard_append(self.web_url)
            self.add_log("Đã sao chép link")

    def show_web(self, url):
        self.web_url = url
        if not url:
            self.web_link.configure(text="Chưa có mạng Wi-Fi")
            return
        self.web_link.configure(text=url)
        try:
            import qrcode
            qr = qrcode.QRCode(border=2, box_size=4)
            qr.add_data(url)
            qr.make(fit=True)
            img = qr.make_image(fill_color=TEXT, back_color="white").convert("RGB").resize((140, 140), Image.NEAREST)
            self.qr_image = ImageTk.PhotoImage(img)
            self.qr_label.configure(image=self.qr_image)
        except Exception as e:  # noqa: BLE001
            self.add_log(f"Không tạo được mã QR: {e}")

    def add_log(self, line):
        self.log_box.configure(state="normal")
        self.log_box.insert("end", line + "\n")
        lines = int(self.log_box.index("end-1c").split(".")[0])
        if lines > 200:
            self.log_box.delete("1.0", f"{lines - 200}.0")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")

    def set_status(self, which, state, text):
        label = self.status_rows[which]
        label.configure(text=text, fg=ST.get(state, TEXT_2))
        if which == "mic":
            self.mic_ok_text = text if state == "ok" else None

    def pump(self):
        try:
            while True:
                kind, payload = self.events.get_nowait()
                if kind == "log":
                    self.add_log(payload)
                elif kind == "status":
                    self.set_status(*payload)
                elif kind == "usb":
                    state, text = payload
                    self.usb_text.configure(text=text, fg=ST.get(state, TEXT))
                elif kind == "web":
                    self.show_web(payload)
        except queue.Empty:
            pass
        # Micro đang thu tiếng: hiện bằng chữ, không dùng thanh mức âm (D-010)
        if self.mic_ok_text:
            speaking = self.bridge.mic_level > 0.06
            self.bridge.mic_level *= 0.8
            self.status_rows["mic"].configure(text="Đang thu tiếng" if speaking else self.mic_ok_text)
        self.root.after(150, self.pump)

    def on_close(self):
        try:
            self.bridge.shutdown()
        finally:
            self.root.destroy()
            os._exit(0)


def main():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:  # noqa: BLE001
            pass
    core.com_init()
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
