#!/usr/bin/env python3
"""tvwall：把 YouTube 影片／直播鋪在桌面圖示底下（Cinnamon / X11）。

不會更動系統桌布設定；關閉程式就露出原本的桌布。
"""
import ctypes
import json
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlparse

os.environ["GDK_BACKEND"] = "x11"

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkX11", "3.0")
gi.require_version("XApp", "1.0")
from gi.repository import Gdk, GdkX11, Gio, GLib, Gtk, XApp  # noqa: E402,F401

ROOT = Path(__file__).resolve().parent
CONFIG = Path(GLib.get_user_config_dir()) / "tvwall" / "config.json"
RETRY_DELAYS = [3, 5, 10, 30, 60, 60, 60, 60]
MAX_RECENT = 10
# 優先用 HLS：YouTube 對部分影片的直接下載格式（https）會回 403
# 只選 SDR：ffmpeg 6.1 打不開 YouTube 的 HDR HLS，會變成有聲音沒畫面
YTDL_FORMAT = (
    "bv*[height<=1080][dynamic_range=SDR][protocol^=m3u8]+ba[protocol^=m3u8]"
    "/b[height<=1080][protocol^=m3u8]"
    "/bv*[height<=1080][dynamic_range=SDR]+ba/b[height<=1080]/b"
)


class Translator:
    """介面文字；翻譯檔在 locales/，新增語系只要多放一個 JSON。"""

    def __init__(self):
        self.tables = {p.stem: json.loads(p.read_text(encoding="utf-8"))
                       for p in sorted((ROOT / "locales").glob("*.json"))}
        self.set_language("auto")

    def set_language(self, lang):
        self.table = self.tables[lang if lang in self.tables else self.detect()]

    def detect(self):
        for name in GLib.get_language_names():  # 例：zh_TW.UTF-8、zh_TW、zh、C
            if name in self.tables:
                return name
            if name.startswith("zh"):
                return "zh_TW"
        return "en"

    def __call__(self, key, **values):
        text = self.table.get(key) or self.tables["en"][key]
        return text.format(**values) if values else text


_ = Translator()


def js_runtime():
    """yt-dlp 解析 YouTube 需要的 JS 執行環境；優先用 install.sh 放在 bin/ 的。"""
    for name in ("deno", "node"):
        path = ROOT / "bin" / name
        if path.exists():
            return f"{name}:{path}"
    for name in ("deno", "node"):
        path = shutil.which(name)
        if path:
            return f"{name}:{path}"
    return None


def clean_url(text):
    """回傳可播放的單支 YouTube 網址；不是的話回傳 None。"""
    text = (text or "").strip()
    if not text or len(text.split()) != 1:
        return None
    if "://" not in text:
        text = "https://" + text
    try:
        u = urlparse(text)
        host = (u.hostname or "").lower()
    except ValueError:
        return None
    if u.scheme not in ("http", "https"):
        return None
    path = u.path.rstrip("/")
    if host == "youtu.be":
        # 統一成 watch 網址，同一支影片才不會重複出現在清單
        return f"https://www.youtube.com/watch?v={path[1:]}" if path else None
    if host != "youtube.com" and not host.endswith(".youtube.com"):
        return None
    if path == "/watch":
        vid = parse_qs(u.query).get("v")
        return f"https://www.youtube.com/watch?v={vid[0]}" if vid else None
    if path.startswith(("/live/", "/shorts/", "/embed/")) or path.endswith("/live"):
        return f"https://www.youtube.com{path}"
    return None


class Config:
    def __init__(self):
        self.data = {"url": None, "mute": True, "recent": [], "favorites": [],
                     "lang": "auto"}
        try:
            self.data.update(json.loads(CONFIG.read_text()))
        except FileNotFoundError:
            pass
        except (ValueError, OSError) as e:
            print("tvwall: " + _("config_error", error=e), file=sys.stderr)
        self.data["url"] = clean_url(self.data["url"])
        for key in ("recent", "favorites"):
            unique = {}
            for item in self.data[key]:
                url = clean_url(item["url"])
                if url:
                    unique.setdefault(url, {"url": url, "title": item["title"]})
            self.data[key] = list(unique.values())

    def save(self):
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        tmp = CONFIG.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2))
        tmp.replace(CONFIG)

    def remember(self, url, title):
        rest = [r for r in self.data["recent"] if r["url"] != url]
        self.data["recent"] = [{"url": url, "title": title}, *rest][:MAX_RECENT]
        self.save()

    def is_favorite(self, url):
        return any(f["url"] == url for f in self.data["favorites"])

    def add_favorite(self, url, title):
        if not self.is_favorite(url):
            self.data["favorites"].append({"url": url, "title": title})
            self.save()

    def remove_favorite(self, url):
        self.data["favorites"] = [f for f in self.data["favorites"] if f["url"] != url]
        self.save()


class WallWindow(Gtk.Window):
    """桌面層視窗，壓在 nemo-desktop 之下。"""

    def __init__(self):
        super().__init__(title="tvwall")
        self.set_type_hint(Gdk.WindowTypeHint.DESKTOP)
        self.set_decorated(False)
        self.set_accept_focus(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.stick()
        self.fit()
        self.connect("delete-event", lambda *_: True)
        self.connect("map-event", lambda *_: self.sink())
        self.get_screen().connect("monitors-changed", lambda *_: self.fit())
        self.realize()
        self.xid = self.get_window().get_xid()

    def fit(self):
        display = Gdk.Display.get_default()
        g = (display.get_primary_monitor() or display.get_monitor(0)).get_geometry()
        self.move(g.x, g.y)
        self.set_default_size(g.width, g.height)
        self.resize(g.width, g.height)

    def sink(self):
        self.get_window().lower()
        GLib.timeout_add(100, self.restack)
        return False

    def restack(self):
        """逼 Cinnamon 重排繪製順序，否則沒有其他視窗時桌面圖示會被蓋住。

        只有桌面層視窗變動時，Cinnamon 只更新 X 的順序、不更新實際繪製的順序，
        要等一般視窗出現才會重排，所以短暫放一個看不見的 1x1 視窗。
        """
        w = Gtk.Window(title="tvwall-restack")
        w.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        w.set_decorated(False)
        w.set_accept_focus(False)
        w.set_focus_on_map(False)
        w.set_skip_taskbar_hint(True)
        w.set_skip_pager_hint(True)
        w.set_opacity(0)
        w.set_default_size(1, 1)
        w.show()
        GLib.timeout_add(300, lambda: w.destroy())
        return False


class Mpv:
    """以 JSON IPC 控制的 mpv 子行程。"""

    def __init__(self, xid, mute, on_event, on_exit):
        self.on_event = on_event
        self.buf = b""
        ours, theirs = socket.socketpair()
        runtime = js_runtime()
        ytdlp = ROOT / "bin" / "yt-dlp"
        libc = ctypes.CDLL(None)
        args = [
            "mpv", "--no-config", "--no-terminal", "--idle=yes", f"--wid={xid}",
            f"--input-ipc-client=fd://{theirs.fileno()}",
            "--hwdec=auto-safe", "--panscan=1.0",
            "--osc=no", "--osd-level=0", "--input-default-bindings=no",
            "--input-vo-keyboard=no", "--input-cursor=no", "--cursor-autohide=no",
            "--stop-screensaver=no", "--audio-client-name=tvwall",
            f"--mute={'yes' if mute else 'no'}",
            f"--script={ROOT / 'tvwall.lua'}",
            f"--ytdl-format={YTDL_FORMAT}",
            f"--script-opts=ytdl_hook-ytdl_path={ytdlp}",
            "--ytdl-raw-options=no-playlist="
            + (f",js-runtimes={runtime}" if runtime else ""),
        ]
        self.proc = subprocess.Popen(
            args, pass_fds=[theirs.fileno()], stdin=subprocess.DEVNULL,
            # 主程式當掉時 mpv 一併結束，不留下孤兒行程
            preexec_fn=lambda: libc.prctl(1, signal.SIGTERM),
        )
        theirs.close()
        self.sock = ours
        self.watch = GLib.io_add_watch(
            ours.fileno(), GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._readable)
        GLib.child_watch_add(GLib.PRIORITY_DEFAULT, self.proc.pid, lambda *_: on_exit())
        for i, name in enumerate(("mute", "pause", "media-title", "file-format",
                                  "hwdec-current", "time-pos", "loop-file", "user-data/tvwall/live",
                                  "user-data/tvwall/video"), 1):
            self.command("observe_property", i, name)

    def command(self, *args):
        try:
            self.sock.sendall(json.dumps({"command": args}).encode() + b"\n")
        except OSError as e:
            print("tvwall: " + _("ipc_error", error=e), file=sys.stderr)

    def _readable(self, *_):
        try:
            chunk = self.sock.recv(65536)
        except OSError:
            chunk = b""
        if not chunk:
            self.watch = 0
            return False
        *lines, self.buf = (self.buf + chunk).split(b"\n")
        for line in lines:
            if line:
                msg = json.loads(line)
                if "event" in msg:
                    self.on_event(msg)
        return True

    def quit(self):
        if self.watch:
            GLib.source_remove(self.watch)
            self.watch = 0
        self.proc.terminate()


class App(Gtk.Application):
    def __init__(self):
        super().__init__(application_id="local.tvwall",
                         flags=Gio.ApplicationFlags.HANDLES_COMMAND_LINE)
        self.mpv = None
        self.props_ = {}
        self.state = "idle"  # idle / loading / playing / error
        self.retries = 0
        self.retry_id = 0
        self.closing = False

    # --- 啟動與指令列 ---
    def do_startup(self):
        Gtk.Application.do_startup(self)
        self.hold()
        self.cfg = Config()
        _.set_language(self.cfg.data["lang"])
        self.win = WallWindow()
        self.icon = XApp.StatusIcon()
        self.icon.set_name("tvwall")
        self.icon.connect("activate", lambda *_: self.toggle_mute())
        self.menu = Gtk.Menu()
        self.icon.set_secondary_menu(self.menu)
        self.start_mpv()
        self.refresh()
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, self.shutdown)

    def do_command_line(self, cl):
        args = cl.get_arguments()[1:]
        cmd = args[0] if args else None
        if cmd is None:
            if self.state in ("idle", "error") and self.cfg.data["url"]:
                self.play(self.cfg.data["url"])
        elif cmd == "mute":
            self.toggle_mute()
        elif cmd == "pause":
            self.toggle_pause()
        elif cmd == "fav":
            self.toggle_favorite()
        elif cmd == "quit":
            self.shutdown()
        elif cmd == "status":
            cl.print_literal(json.dumps(
                {"state": self.state, "url": self.cfg.data["url"], **self.props_},
                ensure_ascii=False, indent=2) + "\n")
        elif clean_url(cmd):
            self.play(clean_url(cmd))
        else:
            cl.printerr_literal(_("usage") + "\n")
            return 2
        return 0

    def shutdown(self, *_):
        self.closing = True
        self.cancel_retry()
        self.win.hide()
        if self.mpv:
            self.mpv.quit()
        self.quit()
        return False

    # --- 播放 ---
    def start_mpv(self):
        self.props_ = {}
        self.mpv = Mpv(self.win.xid, self.cfg.data["mute"], self.on_event, self.on_mpv_exit)

    def on_mpv_exit(self):
        if self.closing:
            return
        self.win.hide()
        self.start_mpv()
        if self.state in ("playing", "loading"):
            self.schedule_retry()

    def play(self, url):
        self.cfg.data["url"] = url
        self.cfg.save()
        self.retries = 0
        self.load()

    def load(self):
        self.cancel_retry()
        self.state = "loading"
        self.mpv.command("set_property", "pause", False)
        self.mpv.command("loadfile", self.cfg.data["url"], "replace")
        self.refresh()

    def cancel_retry(self):
        if self.retry_id:
            GLib.source_remove(self.retry_id)
            self.retry_id = 0

    def schedule_retry(self):
        self.cancel_retry()
        if self.retries >= len(RETRY_DELAYS):
            self.state = "error"
            self.notify_user(_("cannot_play"), _("cannot_play_body"))
            self.refresh()
            return
        delay = RETRY_DELAYS[self.retries]
        self.retries += 1
        self.state = "loading"
        self.refresh()

        def fire():
            self.retry_id = 0
            self.load()
            return False
        self.retry_id = GLib.timeout_add_seconds(delay, fire)

    @property
    def is_live(self):
        return bool(self.props_.get("user-data/tvwall/live"))  # 由 tvwall.lua 設定

    @property
    def has_video(self):
        return self.props_.get("user-data/tvwall/video") is not False

    @property
    def current_title(self):
        title = self.props_.get("media-title") or self.cfg.data["url"]
        if self.is_live:  # yt-dlp 會在直播標題後面加上當下時間
            title = re.sub(r" \d{4}-\d\d-\d\d \d\d:\d\d$", "", title)
        return title

    def on_event(self, msg):
        ev = msg["event"]
        if ev == "property-change":
            name, value = msg["name"], msg.get("data")
            old = self.props_.get(name)
            self.props_[name] = value
            if name in ("mute", "pause", "media-title") and value != old:
                self.refresh()
        elif ev == "playback-restart":
            if self.state == "loading":
                self.state = "playing"
                self.retries = 0
                self.cfg.remember(self.cfg.data["url"], self.current_title)
                self.refresh()
                if not self.has_video:
                    self.notify_user(_("no_video"), _("no_video_body"))
            if self.has_video:
                self.win.show()
            else:
                self.win.hide()
        elif ev == "end-file" and msg.get("reason") in ("eof", "error"):
            self.win.hide()
            if self.retries == 0 and msg["reason"] == "error":
                self.notify_user(_("interrupted"), msg.get("file_error", ""))
            self.schedule_retry()

    def toggle_mute(self):
        mute = not self.cfg.data["mute"]
        self.cfg.data["mute"] = mute
        self.cfg.save()
        self.mpv.command("set_property", "mute", mute)
        self.refresh()

    def toggle_pause(self):
        paused = bool(self.props_.get("pause"))
        if paused and self.is_live:
            self.load()  # 直播恢復時直接跳回最新進度
        else:
            self.mpv.command("set_property", "pause", not paused)

    def toggle_favorite(self):
        url = self.cfg.data["url"]
        if self.cfg.is_favorite(url):
            self.remove_favorite(url)
        elif self.state == "playing":  # 播得出來才有標題，也確定網址有效
            self.cfg.add_favorite(url, self.current_title)
            self.refresh()

    def remove_favorite(self, url):
        self.cfg.remove_favorite(url)
        self.refresh()

    def set_language(self, lang):
        self.cfg.data["lang"] = lang
        self.cfg.save()
        _.set_language(lang)
        self.refresh()

    def paste(self):
        text = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD).wait_for_text()
        url = clean_url(text)
        if url:
            self.play(url)
        else:
            self.notify_user(_("no_url"), _("no_url_body"))

    # --- 介面 ---
    def notify_user(self, title, body):
        n = Gio.Notification.new(f"tvwall: {title}")
        if body:
            n.set_body(body)
        self.send_notification("tvwall", n)

    def refresh(self):
        muted = self.cfg.data["mute"]
        title = {"idle": _("idle"), "loading": _("loading"), "error": _("cannot_play")}.get(
            self.state) or self.props_.get("media-title") or _("playing")
        self.icon.set_icon_name(
            str(ROOT / "icons" / ("tvwall-muted.svg" if muted else "tvwall.svg")))
        self.icon.set_tooltip_text(f"tvwall: {title}\n" + _("tooltip"))

        for child in self.menu.get_children():
            self.menu.remove(child)

        def add(label, handler=None):
            item = Gtk.MenuItem(label=label)
            if handler:
                item.connect("activate", lambda *_: handler())
            else:
                item.set_sensitive(False)
            self.menu.append(item)
            return item

        def shorten(s):
            return s if len(s) <= 40 else s[:39] + "…"

        add(shorten(title))
        self.menu.append(Gtk.SeparatorMenuItem())
        add(_("paste"), self.paste)

        def submenu(entries, handler):
            sub = Gtk.Menu()
            for entry in entries:
                item = Gtk.MenuItem(label=shorten(entry["title"]))
                item.connect("activate", lambda _w, u=entry["url"]: handler(u))
                sub.append(item)
            return sub

        favorites = self.cfg.data["favorites"]
        if favorites:
            sub = submenu(favorites, self.play)
            sub.append(Gtk.SeparatorMenuItem())
            remove = Gtk.MenuItem(label=_("remove_from_list"))
            remove.set_submenu(submenu(favorites, self.remove_favorite))
            sub.append(remove)
            add(_("favorites"), lambda: None).set_submenu(sub)
        if self.cfg.data["recent"]:
            add(_("recent"), lambda: None).set_submenu(
                submenu(self.cfg.data["recent"], self.play))
        self.menu.append(Gtk.SeparatorMenuItem())
        if self.cfg.is_favorite(self.cfg.data["url"]):
            add(_("fav_remove"), self.toggle_favorite)
        elif self.state == "playing":
            add(_("fav_add"), self.toggle_favorite)
        add(_("unmute") if muted else _("mute"), self.toggle_mute)
        if self.state == "playing":
            add(_("resume") if self.props_.get("pause") else _("pause"), self.toggle_pause)
        self.menu.append(Gtk.SeparatorMenuItem())
        # 不認得目前語言的人也要找得到，所以固定附上英文
        languages = Gtk.Menu()
        chosen = self.cfg.data["lang"]
        for code, name in [("auto", _("lang_auto")),
                           *((c, t["_name"]) for c, t in _.tables.items())]:
            item = Gtk.CheckMenuItem(label=name, active=code == chosen)
            item.set_draw_as_radio(True)
            item.connect("activate", lambda _w, c=code: self.set_language(c))
            languages.append(item)
        add("🌐 Language", lambda: None).set_submenu(languages)
        add(_("quit"), self.shutdown)
        self.menu.show_all()


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
