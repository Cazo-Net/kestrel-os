#!/usr/bin/python3
"""The home screen of Valcon Lab: all apps of both sides, the bar with the open windows, and "Add an app"."""
import os
import pathlib
import subprocess
import sys
import threading
import time
import urllib.parse
import urllib.request

import cairo
import gi
gi.require_version("Gdk", "3.0")
gi.require_version("Gtk", "3.0")
gi.require_version("Wnck", "3.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, Pango, Wnck  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import menu  # noqa: E402
import switch  # noqa: E402

DOWNLOADS = pathlib.Path.home() / "Downloads"
BAR = 52
HIDDEN = {"openbox.desktop", "libfm-pref-apps.desktop", "pcmanfm-desktop-pref.desktop", "org.xfce.mousepad-settings.desktop"}
NAMES = {"pcmanfm.desktop": "Files", "lxterminal.desktop": "Terminal", "org.xfce.mousepad.desktop": "Text editor"}
# name, side, what it is, how to get it
PICKS = [
    ("7-Zip", "windows", "Packs and unpacks files. 2 MB",
     "https://github.com/ip7z/7zip/releases/download/25.01/7z2501-x64.exe"),
    ("AssaultCube", "windows", "A free 3D shooter. 48 MB",
     "https://github.com/assaultcube/AC/releases/download/v1.3.0.2/AssaultCube_v1.3.0.2_LockdownEdition.exe"),
    ("Firefox", "linux", "The web browser. About 80 MB", "apt:firefox-esr"),
    ("VLC", "linux", "Plays videos and music", "apt:vlc"),
]
CSS = """
* { font-family: Inter, sans-serif; }
.home { color: #f2efe9; }
.big { font-size: 30px; font-weight: 700; }
.soft { color: #9aa1ab; font-size: 14px; }
.group { font-size: 13px; font-weight: 600; color: #f7931e; }
.tile { background: rgba(255,255,255,.045); border: 1px solid rgba(255,255,255,.10); border-radius: 14px;
        padding: 14px 6px; color: #f2efe9; box-shadow: none; text-shadow: none; }
.tile:hover { background: rgba(255,255,255,.10); border-color: rgba(247,147,30,.65); }
.tile label { font-size: 13px; }
.main { background: #f7931e; color: #14100a; border: none; border-radius: 10px; padding: 9px 18px; font-weight: 600;
        box-shadow: none; text-shadow: none; }
.main:hover { background: #ffa63f; }
.quiet { background: rgba(255,255,255,.07); color: #f2efe9; border: 1px solid rgba(255,255,255,.12); border-radius: 10px;
         padding: 9px 18px; box-shadow: none; text-shadow: none; }
.quiet:hover { background: rgba(255,255,255,.13); }
.bar { background: #111317; border-top: 1px solid #23262b; color: #f2efe9; }
.bar button { background: transparent; border: none; border-radius: 9px; box-shadow: none; color: #d7dbe1;
              padding: 4px 10px; text-shadow: none; }
.bar button:hover { background: rgba(255,255,255,.08); }
.bar button.now { background: rgba(247,147,30,.18); }
.kind { font-size: 10px; font-weight: 600; border-radius: 5px; padding: 1px 6px; }
.windows { color: #8cc4ff; background: rgba(76,143,214,.22); }
.linux { color: #ffcf7a; background: rgba(251,179,21,.18); }
.row { border-radius: 12px; background: rgba(255,255,255,.045); padding: 10px 14px; }
"""


def is_windows(info):
    command = info.get_commandline() or ""
    return info.get_string("X-Valcon-Kind") == "windows" or "wine " in command or ".exe" in command.lower()


def styled(widget, *classes):
    for name in classes:
        widget.get_style_context().add_class(name)
    return widget


def side_label(windows):
    return styled(Gtk.Label(label="Windows" if windows else "Linux", valign=Gtk.Align.CENTER), "kind", "windows" if windows else "linux")


def label(text, *classes, **more):
    return styled(Gtk.Label(label=text, **{"xalign": 0, **more}), *classes)


def button(text, style, act, **more):
    made = styled(Gtk.Button(label=text, valign=Gtk.Align.CENTER, **more), style)
    made.connect("clicked", act)
    return made


def start(command):
    return subprocess.Popen(command, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


class Home(Gtk.Window):
    """The desktop behind all windows."""

    def __init__(self, width, height):
        super().__init__(type_hint=Gdk.WindowTypeHint.DESKTOP, title="Home")
        self.set_default_size(width, height)
        self.set_app_paintable(True)
        self.logo = GdkPixbuf.Pixbuf.new_from_file_at_size(str(HERE / "logo.svg"), height * 3 // 4, height * 3 // 4)
        self.connect("draw", self.paint)
        styled(self, "home")
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=44, margin_bottom=BAR)
        top = Gtk.Box(spacing=12)
        words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        words.add(label("Valcon Lab", "big"))
        words.add(label("Windows and Linux apps on one system. An early test, not for real work.", "soft"))
        top.pack_start(words, True, True, 0)
        top.pack_end(button("Add an app", "main", lambda *_: Add().show_all()), False, False, 0)
        top.pack_end(button("What it learned", "quiet", lambda *_: Learned().show_all()), False, False, 0)
        page.add(top)
        self.groups = {}
        for windows, name in ((True, "Windows apps"), (False, "Linux apps")):
            page.add(label(name, "group", margin_top=18))
            flow = Gtk.FlowBox(selection_mode=Gtk.SelectionMode.NONE, max_children_per_line=12, min_children_per_line=4,
                               column_spacing=8, row_spacing=8, homogeneous=True, halign=Gtk.Align.START)
            page.add(flow)
            self.groups[windows] = flow
        scroll = Gtk.ScrolledWindow(hscrollbar_policy=Gtk.PolicyType.NEVER)
        scroll.add(page)
        self.add(scroll)
        self.waiting, self.seen = 0, None
        self.look_for_installed()
        self.fill()
        GLib.timeout_add_seconds(3, self.look_for_installed)
        self.monitor = Gio.AppInfoMonitor.get()
        self.monitor.connect("changed", self.changed)

    def paint(self, _widget, cr):
        width, height = self.get_allocated_width(), self.get_allocated_height()
        light = cairo.RadialGradient(width * .82, height * .3, 0, width * .82, height * .3, width * .8)
        light.add_color_stop_rgb(0, .15, .115, .075)
        light.add_color_stop_rgb(1, .04, .047, .058)
        cr.set_source(light)
        cr.paint()
        Gdk.cairo_set_source_pixbuf(cr, self.logo, width - self.logo.get_width() * .85, height * .16)
        cr.paint_with_alpha(.07)

    def look_for_installed(self):
        """An installer has added or removed a shortcut in the Windows Start menu."""
        now = [(str(file), file.stat().st_mtime) for file in menu.shortcuts() if file.exists()]
        if now != self.seen:
            self.seen = now
            if menu.update():
                self.changed()
        return True

    def changed(self, *_):
        if not self.waiting:
            self.waiting = GLib.timeout_add(700, self.fill)

    def fill(self):
        self.waiting = 0
        for flow in self.groups.values():
            for child in flow.get_children():
                flow.remove(child)
        apps = [a for a in Gio.AppInfo.get_all() if a.should_show() and a.get_id() not in HIDDEN
                and "uninstall" not in a.get_name().lower()]
        for app in sorted(apps, key=lambda a: a.get_name().lower()):
            box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            icon = Gtk.Image.new_from_gicon(app.get_icon() or Gio.ThemedIcon.new("application-x-executable"), Gtk.IconSize.DIALOG)
            icon.set_pixel_size(44)
            box.add(icon)
            box.add(Gtk.Label(label=NAMES.get(app.get_id(), app.get_name()), ellipsize=Pango.EllipsizeMode.END,
                              max_width_chars=14, width_chars=14))
            tile = styled(Gtk.Button(tooltip_text=app.get_description() or app.get_name()), "tile")
            tile.add(box)
            tile.connect("clicked", self.launch, app)
            self.groups[is_windows(app)].add(tile)
        self.show_all()
        return False

    def launch(self, tile, app):
        tile.set_sensitive(False)
        GLib.timeout_add(1500, lambda: tile.set_sensitive(True))
        try:
            app.launch([], self.get_display().get_app_launch_context())
        except GLib.Error as error:
            switch.say(f"{app.get_name()} did not start", error.message)


class Learned(Gtk.Window):
    """What the switch knows about the apps that were opened."""

    def __init__(self):
        super().__init__(title="What the switch learned", window_position=Gtk.WindowPosition.CENTER, default_width=620, default_height=420)
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=22)
        scroll = Gtk.ScrolledWindow()
        scroll.add(page)
        self.add(scroll)
        apps = sorted(switch.remembered().values(), key=lambda app: -app["last"])
        page.add(label("Every app you open is recognized by what is in its file. The way that worked is used again next time.",
                       "soft", wrap=True, max_width_chars=60, margin_bottom=8))
        if not apps:
            page.add(label("Nothing yet. Open an app file, or add one."))
        for app in apps:
            row = styled(Gtk.Box(spacing=12), "row")
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            words.add(label(app["name"], ellipsize=Pango.EllipsizeMode.MIDDLE))
            words.add(label(f"{app['what']}, " + (f"runs as: {app['way']}" if app["worked"] else "did not start in any way"), "soft"))
            row.pack_start(words, True, True, 0)
            row.pack_end(side_label(app["side"] == "windows"), False, False, 0)
            page.add(row)


class Add(Gtk.Window):
    """Get an app: one click, a web address, or a file."""

    def __init__(self):
        super().__init__(title="Add an app", window_position=Gtk.WindowPosition.CENTER, default_width=600)
        self.gone = False
        self.connect("destroy", lambda *_: setattr(self, "gone", True))
        page = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8, border_width=22)
        self.add(page)
        page.add(label("Try one of these", "group"))
        for name, side, about, source in PICKS:
            row = styled(Gtk.Box(spacing=12), "row")
            words = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            words.add(label(name))
            words.add(label(about, "soft"))
            row.pack_start(words, True, True, 0)
            row.pack_end(button("Get", "quiet", lambda _b, source=source: self.get(source)), False, False, 0)
            row.pack_end(side_label(side == "windows"), False, False, 0)
            page.add(row)
        page.add(label("Or paste a download address (.exe, .msi, .zip, .deb, .AppImage)", "group", margin_top=12))
        line = Gtk.Box(spacing=8)
        self.address = Gtk.Entry(placeholder_text="https://")
        self.address.connect("activate", lambda *_: self.get(self.address.get_text()))
        line.pack_start(self.address, True, True, 0)
        line.add(button("Download", "main", lambda *_: self.get(self.address.get_text())))
        page.add(line)
        page.add(button("Open a file from a USB stick or this computer", "quiet", self.choose, margin_top=8))
        self.state = label("Only add apps you trust: this test system does not check them.", "soft", margin_top=8, wrap=True,
                           max_width_chars=60)
        page.add(self.state)
        self.progress = Gtk.ProgressBar(no_show_all=True)
        page.add(self.progress)

    def choose(self, *_):
        dialog = Gtk.FileChooserDialog(title="Open an app", transient_for=self)
        dialog.add_buttons("Cancel", Gtk.ResponseType.CANCEL, "Open", Gtk.ResponseType.OK)
        if dialog.run() == Gtk.ResponseType.OK:
            start(["valcon-open", dialog.get_filename()])
        dialog.destroy()

    def get(self, source):
        source = source.strip()
        if source.startswith("apt:"):
            start(["lxterminal", "--no-remote", "-e", f"/usr/lib/valcon-lab/in-terminal apt {source[4:]}"])
        elif source.startswith(("https://", "http://")):
            self.progress.show()
            self.tell("Downloading ...", 0)
            threading.Thread(target=self.download, args=(source,), daemon=True).start()
        else:
            self.tell("This is not a web address. It should begin with https://", None)

    def tell(self, text, share):
        if not self.gone:
            self.state.set_text(text)
            if share is None:
                self.progress.hide()
            else:
                self.progress.set_fraction(share)
        return False

    def download(self, address):
        part = None
        try:
            DOWNLOADS.mkdir(exist_ok=True)
            request = urllib.request.Request(address, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=30) as answer:
                name = answer.headers.get_filename() or urllib.parse.unquote(urllib.parse.urlparse(address).path)
                target = DOWNLOADS / (os.path.basename(name.replace("\\", "/")) or "download")
                part = target.with_name(target.name + ".part")
                size, done, told = int(answer.headers.get("Content-Length") or 0), 0, 0
                with part.open("wb") as file:
                    while piece := answer.read(1 << 18):
                        file.write(piece)
                        done += len(piece)
                        if time.monotonic() - told > .2:
                            told = time.monotonic()
                            GLib.idle_add(self.tell, f"Downloading {target.name}: {done / 1e6:.0f} MB", done / size if size else 0)
                if size and done != size:
                    raise OSError("the connection ended too early")
            part.replace(target)
        except (OSError, ValueError) as error:
            if part:
                part.unlink(missing_ok=True)
            GLib.idle_add(self.tell, f"The download did not work: {error}", None)
            return
        GLib.idle_add(self.tell, f"Opening {target.name}. It is also in Downloads.", None)
        start(["valcon-open", str(target)])


class Bar(Gtk.Window):
    """Open windows of both sides, the time and the off switch."""

    def __init__(self, width, height):
        super().__init__(type_hint=Gdk.WindowTypeHint.DOCK, title="Bar")
        self.set_size_request(width, BAR)
        self.move(0, height - BAR)
        box = styled(Gtk.Box(spacing=6), "bar")
        self.add(box)
        falcon = Gtk.Button(tooltip_text="Home", valign=Gtk.Align.CENTER)
        falcon.add(Gtk.Image.new_from_pixbuf(GdkPixbuf.Pixbuf.new_from_file_at_size(str(HERE / "logo.svg"), 30, 30)))
        falcon.connect("clicked", lambda *_: self.screen.toggle_showing_desktop(not self.screen.get_showing_desktop()))
        box.pack_start(falcon, False, False, 6)
        self.list = Gtk.Box(spacing=4)
        box.pack_start(self.list, True, True, 0)
        off = Gtk.MenuButton(valign=Gtk.Align.CENTER, image=Gtk.Image.new_from_icon_name("system-shutdown-symbolic", Gtk.IconSize.BUTTON), direction=Gtk.ArrowType.UP)
        menu = Gtk.Menu()
        for name, verb in (("Restart", "reboot"), ("Turn off", "poweroff")):
            item = Gtk.MenuItem(label=name)
            item.connect("activate", lambda _item, verb=verb: start(["sudo", "systemctl", verb]))
            menu.append(item)
        menu.show_all()
        off.set_popup(menu)
        box.pack_end(off, False, False, 8)
        self.clock = Gtk.Label()
        box.pack_end(self.clock, False, False, 6)
        self.memory = label("", "soft")
        box.pack_end(self.memory, False, False, 6)
        self.tick()
        GLib.timeout_add_seconds(5, self.tick)
        self.screen = Wnck.Screen.get_default()
        self.screen.force_update()
        for signal in ("window-closed", "active-window-changed"):
            self.screen.connect(signal, lambda *_: self.windows())
        self.screen.connect("window-opened", self.opened)
        self.windows()
        self.connect("map", self.keep_free, width)

    def opened(self, _screen, window):
        window.connect("name-changed", lambda *_: self.windows())
        self.windows()

    def keep_free(self, _widget, width):
        """Maximized windows end above the bar."""
        gi.require_version("GdkX11", "3.0")
        from gi.repository import GdkX11  # noqa: F401
        start(["xprop", "-id", str(self.get_window().get_xid()), "-f", "_NET_WM_STRUT_PARTIAL", "32c", "-set",
               "_NET_WM_STRUT_PARTIAL", f"0,0,0,{BAR},0,0,0,0,0,0,0,{width - 1}"])

    def tick(self):
        self.clock.set_text(time.strftime("%H:%M"))
        with open("/proc/meminfo") as file:
            values = {line.split(":")[0]: int(line.split()[1]) for line in file}
        self.memory.set_text(f"{(values['MemTotal'] - values['MemAvailable']) / 1048576:.1f} GB used")
        return True

    def windows(self):
        for child in self.list.get_children():
            self.list.remove(child)
        now = self.screen.get_active_window()
        for window in self.screen.get_windows():
            if window.is_skip_tasklist():
                continue
            box = Gtk.Box(spacing=8)
            box.add(Gtk.Image.new_from_pixbuf(window.get_mini_icon()))
            box.add(Gtk.Label(label=window.get_name(), ellipsize=Pango.EllipsizeMode.END, max_width_chars=20))
            box.add(side_label((window.get_class_group_name() or "").lower().endswith(".exe")))
            made = Gtk.Button(valign=Gtk.Align.CENTER)
            made.add(box)
            if window == now:
                styled(made, "now")
            made.connect("clicked", self.press, window)
            self.list.add(made)
        self.list.show_all()

    def press(self, _button, window):
        if window.is_active():
            window.minimize()
        else:
            window.activate(Gtk.get_current_event_time())


def main():
    style = Gtk.CssProvider()
    style.load_from_data(CSS.encode())
    screen = Gdk.Screen.get_default()
    Gtk.StyleContext.add_provider_for_screen(screen, style, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    # A new screen size, such as a larger VMware window: begin again with the new size (.xinitrc restarts this).
    screen.connect("size-changed", lambda *_: Gtk.main_quit())
    display = Gdk.Display.get_default()
    area = (display.get_primary_monitor() or display.get_monitor(0)).get_geometry()
    Home(area.width, area.height).show_all()
    Bar(area.width, area.height).show_all()
    Gtk.main()


main()
