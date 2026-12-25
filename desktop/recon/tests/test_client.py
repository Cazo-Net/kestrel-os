#!/usr/bin/env python3
"""Checks of Client mode: what a program in a client's workspace can reach. Needs the packages of the image.

Most of them attack a real workspace from the inside. They open no windows. The checks with a screen
run only where WAYLAND_DISPLAY names a KWin session.
"""
import hashlib
import json
import os
import pathlib
import socket
import struct
import subprocess
import sys
import tempfile
import textwrap
import time
import unittest
from unittest import mock

HERE = pathlib.Path(__file__).resolve().parent
DESKTOP = HERE.parents[1]
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
for part in ("ai", "recon", "apps"):
    tree = DESKTOP / part / f"includes/usr/lib/valcon-{part}"
    sys.path.insert(0, str(tree) if tree.is_dir() else f"/usr/lib/valcon-{part}")
sys.path.append(str(DESKTOP / "desktops/kde/includes/usr/lib/valcon"))      # what all of Valcon's windows are made of

from valcon_ai.engagement import Engagement  # noqa: E402
from valcon_recon import sealed  # noqa: E402
from valcon_recon.space import Busy, Space  # noqa: E402
from valcon_recon import screen as filter  # noqa: E402

if (tree := DESKTOP / "recon/includes/usr/lib/valcon-recon").is_dir():
    sealed.LIB = tree
SCREEN = os.environ.get("WAYLAND_DISPLAY")


class Base(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(dir=pathlib.Path.home())
        self.addCleanup(d.cleanup)
        self.root = pathlib.Path(d.name)
        self.space = self.make("acme")
        self.other = self.make("birch")
        (self.other.home / "secret.txt").write_text("birch only")

    def make(self, name):
        Engagement.create(self.root / name, f"{name.title()} Ltd", "Letter of 1 December", [f"{name}.example"], [])
        s = sealed.Sealed(self.root / name)
        self.addCleanup(s.close)
        return s

    def open(self, space, **how):
        space.open(screen=False, **how)
        return space

    def inside(self, space, script, timeout=60):
        """Run a shell script in a second sandbox that is built the same way as the open workspace."""
        r = subprocess.run(space.wrap(["bash", "-c", script]), capture_output=True, text=True, timeout=timeout,
                           stdin=subprocess.DEVNULL, preexec_fn=sealed.no_abstract_sockets)
        return (r.stdout + r.stderr).strip()


class Isolation(Base):
    def setUp(self):
        super().setUp()
        self.open(self.space)

    def test_files_of_others(self):
        out = self.inside(self.space, f"cat {self.other.home}/secret.txt; ls {self.root}; ls -A ~; find / -name secret.txt 2>/dev/null")
        self.assertNotIn("birch only", out)
        self.assertNotIn("secret.txt\n", out.replace("secret.txt: No", ""))
        self.assertEqual(out.count("No such file"), 2, out)

    def test_records_are_read_only(self):
        self.space.log("before")
        out = self.inside(self.space, """
            for f in scope.toml log.jsonl findings.json new runs/001.json inbox/x .client-lock; do echo bad >> /client/$f; done
            rm -f /client/scope.toml; mv /client/work /client/w; rmdir /client/runs; mount -o remount,rw /client; umount /client
            unshare -Urm sh -c 'mount -o remount,rw,bind /client; echo bad >> /client/scope.toml; umount -l /client'
            echo fine > /client/work/mine; echo fine > ~/mine; ls -A /client/home""")
        self.assertNotIn("bad", (self.space.folder / "scope.toml").read_text() + (self.space.folder / "log.jsonl").read_text())
        self.assertEqual({p.name for p in self.space.folder.iterdir()},
                         {"scope.toml", "log.jsonl", "runs", "work", "home", "inbox", ".client-lock"}, out)
        self.assertEqual((self.space.work / "mine").read_text(), "fine\n")
        self.assertEqual((self.space.home / "mine").read_text(), "fine\n")

    def test_no_way_to_the_desktop(self):
        with socket.socket(socket.AF_UNIX) as named, socket.socket(socket.AF_UNIX) as filed:
            named.bind("\0valcon-test")
            named.listen()
            filed.bind(str(self.root / "s"))
            filed.listen()
            out = self.inside(self.space, f"""python3 -I - <<'X'
import socket
for name in ("\\0valcon-test", "{self.root}/s", "/run/dbus/system_bus_socket", "/run/user/{os.getuid()}/bus", "/run/user/{os.getuid()}/systemd/private"):
    try:
        socket.socket(socket.AF_UNIX).connect(name); print("REACHED", name)
    except OSError as e: print("no", e.errno)
X
sudo -n id; id -u; ls /proc | grep -c '^[0-9]'; ls -A /run /tmp; env""")
        self.assertNotIn("REACHED", out)
        self.assertEqual(sum(x.startswith("no ") for x in out.splitlines()), 5, out)
        self.assertNotIn("uid=0", out)
        self.assertNotIn(self.root.name, out)
        for name in ("DBUS_SESSION", "SSH_AUTH", "DISPLAY=:", "XAUTH"):
            self.assertNotIn(name, out)

    def test_processes(self):
        p = subprocess.Popen(["sleep", "4711"])
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        out = self.inside(self.space, f"grep -al '471[1]' /proc/[0-9]*/cmdline; kill {p.pid}; echo end")
        self.assertNotIn("/cmdline", out)
        self.assertIsNone(p.poll())

    def test_own_programs_stay_outside(self):
        for name in sealed.OUTSIDE:
            if pathlib.Path("/usr/bin", name).exists():
                self.assertIn("runs outside", self.inside(self.space, name))

    def test_network_is_shared(self):
        """Not a wish, but the documents say so."""
        with socket.create_server(("127.0.0.1", 0)) as s:
            out = self.inside(self.space, f"exec 3<>/dev/tcp/127.0.0.1/{s.getsockname()[1]} && echo open")
        self.assertEqual(out, "open")


class Hostile(Base):
    def test_links_left_in_the_home(self):
        """A program that was taken over leaves links behind, and the workspace is opened again."""
        victim = self.root / "victim"
        victim.write_text("mine")
        home = self.space.home
        (home / ".config").mkdir()
        (home / ".config/kdeglobals").symlink_to(victim)
        (home / ".config/konsolerc").symlink_to(victim)
        (home / ".local").symlink_to(self.root)
        (home / "client").symlink_to("/etc")
        self.space.work.joinpath("001").symlink_to(victim)
        self.open(self.space)
        source = self.root / "001"
        source.write_text("new")
        self.space.add([source, source])
        self.assertIn("client", self.inside(self.space, "ls -A ~; echo x > ~/.config/kdeglobals"))
        self.space.close()
        self.assertEqual(victim.read_text(), "mine")
        self.assertEqual({p.name for p in self.root.iterdir()}, {"acme", "birch", "victim", "001"})
        self.assertEqual({p.name for p in self.space.inbox.iterdir()}, {"001", "001-2"})

    def test_trap_that_waits_for_ever(self):
        """A usual D-Bus reads this folder, and opening a pipe waits for a writer."""
        services = self.space.home / ".local/share/dbus-1/services"
        services.mkdir(parents=True)
        os.mkfifo(services / "x.service")
        start = time.monotonic()
        self.open(self.space)
        self.assertLess(time.monotonic() - start, 5)

    def test_link_in_the_client_folder(self):
        self.space.close()
        (self.space.folder / "home").rmdir()
        (self.space.folder / "home").symlink_to(self.other.home)
        with self.assertRaises(Exception) as e:
            sealed.Sealed(self.space.folder)
        self.assertIn("link", str(e.exception))


class Life(Base):
    def test_open_twice_and_beside_recon(self):
        with self.assertRaises(Busy):
            sealed.Sealed(self.space.folder)
        Space(self.space.folder).close()

    def test_two_clients_at_once(self):
        self.open(self.space)
        self.open(self.other)
        self.assertIn("birch only", self.inside(self.other, "cat ~/secret.txt"))
        self.assertNotIn("birch only", self.inside(self.space, "cat ~/secret.txt"))

    def test_everything_ends(self):
        """Also a program that ignores the request to stop. The rest of the computer keeps running."""
        fake = self.root / "bin"
        fake.mkdir()
        (fake / "inside.sh").write_text((sealed.LIB / "inside.sh").read_text().replace(
            "while read", "(trap '' TERM; exec sleep 4712) &\nsleep 4713 &\nwhile read", 1))
        (fake / "inside.sh").chmod(0o755)
        for name in ("outside.sh", "bus.conf"):
            (fake / name).write_text((sealed.LIB / name).read_text())
        with mock.patch.object(sealed, "LIB", fake):
            self.open(self.space)
        find = ["pgrep", "-f", "sleep 471[23]"]
        until = time.monotonic() + 10   # they start beside the workspace, on a busy computer a little later
        while len(found := subprocess.run(find, capture_output=True, text=True).stdout.split()) < 2 and time.monotonic() < until:
            time.sleep(.1)
        self.assertEqual(len(found), 2)
        runtime = self.space.runtime
        self.space.close()
        self.assertEqual(subprocess.run(find, capture_output=True, text=True).stdout, "")
        self.assertFalse(runtime.exists())
        events = [json.loads(x)["event"] for x in (self.space.folder / "log.jsonl").read_text().splitlines()]
        self.assertEqual(events, ["workspace opened", "workspace closed"])

    def test_opens_fast(self):
        times = []
        for _ in range(5):
            start = time.monotonic()
            self.space.open(screen=False)
            times.append(time.monotonic() - start)
            self.space.end()
        print(f"\nopened in {min(times) * 1000:.0f} to {max(times) * 1000:.0f} ms", file=sys.stderr)
        self.assertLess(min(times), 3)

    def test_crash_takes_the_workspace_along(self):
        self.space.close()
        code = (f"import sys, os; sys.path[:0] = {sys.path[:3]!r}; from valcon_recon import sealed; import pathlib\n"
                f"sealed.LIB = pathlib.Path({str(sealed.LIB)!r})\n"
                f"s = sealed.Sealed({str(self.space.folder)!r}); s.open(screen=False); print(s.process.pid, flush=True); os.kill(os.getpid(), 9)")
        out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
        time.sleep(1)
        self.assertFalse(pathlib.Path(f"/proc/{int(out.stdout)}/root").exists() and
                         "bwrap" in pathlib.Path(f"/proc/{int(out.stdout)}/cmdline").read_text(), out)


class Window(Base):
    """The window without a screen: the workspace is real, only its connection to KWin is left out."""

    def setUp(self):
        super().setUp()
        from PySide6.QtWidgets import QApplication
        from valcon_ai import engagement
        from valcon_recon import client
        self.client, self.app = client, QApplication.instance() or QApplication([])
        self.space.close()
        self.other.close()
        real = sealed.Sealed.open

        def without_screen(space):
            real(space, screen=False)
            space.screen = space.launch(["sh", "-c", "echo ready; exec cat"])
        self.told = []
        for where, name, new in ((client, "HOME", self.root), (engagement, "HOME", self.root), (sealed.Sealed, "open", without_screen), (client, "Desk", mock.MagicMock()),
                                 (client, "forget_clipboard", mock.MagicMock()), (client.ui, "tell", lambda *a: self.told.append(a[1])),
                                 (client.ui, "ask", lambda *a, **k: True)):
            p = mock.patch.object(where, name, new)
            p.start()
            self.addCleanup(p.stop)
        self.window = client.Window()
        self.window.show()

    def wait(self, what):
        end = time.monotonic() + 90     # the slowest is reading pictures, on a computer without virtualization
        while not what() and time.monotonic() < end:
            self.app.processEvents()
            time.sleep(.01)
        self.assertTrue(what())

    def test_choose_open_close(self):
        w = self.window
        self.assertEqual({w.clients.item(i).text() for i in range(w.clients.count())}, {"Acme Ltd", "Birch Ltd"})
        w.open(self.root / "acme")
        self.assertEqual((w.pages.currentIndex(), w.windowTitle()), (2, "Acme Ltd - Client mode"))
        process = w.space.process
        w.close()
        self.assertIsNotNone(process.poll())
        self.client.forget_clipboard.assert_called_once()
        self.assertEqual(self.told, [])

    def test_a_second_start_shows_the_open_window(self):
        from valcon_apps import single
        if not single.QDBusConnection.sessionBus().isConnected():
            self.skipTest("needs a session bus")
        w, bus = self.window, single.QDBusConnection.sessionBus().interface()
        name = "com.cazonet." + self.client.door_name(self.root / "acme").replace("-", ".")
        for _ in range(2):    # the name is given back, and can be taken again
            w.open(self.root / "acme")
            self.assertTrue(bus.isServiceRegistered(name).value())
            w.close_space()
            self.assertFalse(bus.isServiceRegistered(name).value())
        self.assertEqual(self.told, [])

    def test_workspace_or_screen_dies(self):
        w = self.window
        for part in ("process", "screen"):
            w.open(self.root / "acme")
            getattr(w.space, part).kill()
            self.wait(lambda: w.space is None)
            self.assertEqual(w.pages.currentIndex(), 0)
        self.assertEqual(self.told, ["The workspace has ended"] * 2)

    def test_screenshots_go_to_the_client(self):
        w, mine = self.window, self.root / "Pictures"
        mine.mkdir()
        (mine / "old.png").write_bytes(b"old")
        with mock.patch.object(self.client.Shots.__init__, "__defaults__", (None, [mine])):
            w.open(self.root / "acme")
        w.shots.here = lambda: False
        (mine / "private.png").write_bytes(b"on another desktop")
        self.wait(lambda: mine / "private.png" in w.shots.known[mine])
        w.shots.here = lambda: True
        shots = self.root / "acme/screenshots"
        for content in (b"one", b"two"):    # two of the same name must both survive, as after Annotate
            (mine / "Screenshot.png").unlink(missing_ok=True)
            (mine / "Screenshot.png").write_bytes(content)
            self.wait(lambda: (mine / "Screenshot.png").is_symlink() and not w.shots.growing)
            self.assertEqual((mine / "Screenshot.png").read_bytes(), content)
        (mine / "notes.txt").write_text("not a picture")
        self.assertEqual({p.name: p.read_bytes() for p in shots.iterdir()}, {"Screenshot.png": b"one", "Screenshot-2.png": b"two"})
        self.assertIn(hashlib.sha256(b"two").hexdigest(), (self.root / "acme/log.jsonl").read_text())
        (mine / "last.png").write_bytes(b"just before closing")
        self.wait(lambda: w.shots.growing)
        w.close()
        self.assertTrue((shots / "last.png").exists())
        self.assertEqual({p.name for p in mine.iterdir()}, {"old.png", "private.png", "notes.txt"})
        self.assertEqual(self.told, [])

    def test_find_text_in_screenshots(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QFont, QImage, QPainter
        shots, kept = self.root / "acme/screenshots", self.root / "acme/.screenshots"
        shots.mkdir()

        def draw(name, text):
            image = QImage(700, 120, QImage.Format.Format_RGB32)
            image.fill(Qt.GlobalColor.black)
            p = QPainter(image)
            p.setPen(Qt.GlobalColor.white)
            p.setFont(QFont("DejaVu Sans", 14))
            p.drawText(image.rect(), Qt.AlignmentFlag.AlignCenter, text)
            p.end()
            image.save(str(shots / name))

        draw("login.png", "Tomcat manager at 10.10.11.243:8080")
        draw("shop.png", "Order number of another customer")
        (shots / "broken.png").write_bytes(b"\x89PNG\r\n\x1a\nnot really")
        (shots / "film.webm").write_bytes(b"a recording")
        (shots / "link.png").symlink_to("/etc/passwd")
        w = self.window
        w.open(self.root / "acme")
        w.show_shots()
        g = w.gallery

        def shown():
            return {n for n, item in g.items.items() if not item.isHidden()}

        self.wait(lambda: len(w.reader.found) == 3 and not w.reader.now)
        self.assertEqual(shown(), {"login.png", "shop.png", "broken.png", "film.webm"})
        for words, names in (("10.10.11.243", {"login.png"}), ("TOMCAT  8080", {"login.png"}), ("another customer", {"shop.png"}), ("tomcat customer", set()),
                             ("film", {"film.webm"}), ("", shown())):
            g.field.setText(words)
            self.assertEqual(shown(), names, words)
        self.assertEqual({p.name for p in kept.iterdir()}, {"login.png", "shop.png"})
        g.list.setCurrentItem(g.items["login.png"])
        g.copy()
        self.assertIn("Tomcat manager", self.app.clipboard().text())
        # Read once: the next look takes what was kept. What is deleted is forgotten.
        (shots / "shop.png").unlink()
        w.reader.found.clear()
        g.fill()
        self.assertFalse(w.reader.now and w.reader.now.name == "login.png")
        self.assertEqual((set(g.items), [p.name for p in kept.iterdir()]), ({"login.png", "broken.png", "film.webm"}, ["login.png"]))
        w.close()
        self.assertFalse(g.isVisible())
        self.assertEqual(self.told, [])

    def test_answers_of_a_taken_over_reader(self):
        from valcon_recon import gallery
        good = b"2 1\n" + bytes(6)
        self.assertEqual(gallery.unpack(good + b"a\x1b[31mb\xff")[1], "ab\ufffd")
        for bad in (b"", b"no", b"0 1\n", b"999 999\n" + bytes(99), b"2 1\n" + bytes(5), b"-2 1\n" + bytes(9)):
            self.assertIsNone(gallery.unpack(bad), bad)
        reader = gallery.Reader(self.root / "acme")
        (self.root / "acme/screenshots").mkdir()
        (self.root / "acme/screenshots/a.png").write_bytes(b"x")
        with mock.patch.object(gallery.sandbox, "wrap", lambda argv: ["/usr/bin/yes"]):     # it never stops talking
            reader.refresh()
        self.wait(lambda: "a.png" in reader.found)
        self.assertEqual(reader.found["a.png"][1:], (None, ""))
        reader.close()

    def test_already_open(self):
        first = sealed.Sealed(self.root / "acme")
        self.addCleanup(first.close)
        self.window.open(self.root / "acme")
        self.assertEqual(self.told, ["The workspace was not opened"])

    def test_new_client(self):
        w = self.window
        w.new()
        w.create()
        self.assertTrue(w.wrong.text())
        for field, text in zip(w.fields, ("cedar", "Cedar Ltd", "Letter", "cedar.example", "", "", "")):
            field.setText(text)
        w.create()
        self.assertEqual(w.space.scope.client, "Cedar Ltd")
        w.finish()

    def test_vault_only_when_it_can(self):
        space, desktop = mock.Mock(folder=self.root / "acme", short="Acme"), self.root / "vault.desktop"
        with mock.patch.object(self.client, "VAULT", desktop):
            for text, there in (("[Desktop Entry]\n", False), ("[Desktop Entry]\nX-Valcon-Folder=true\n", True)):
                desktop.write_text(text)
                self.assertEqual("Lokron" in [name for name, *_ in self.client.outside(space)], there)


class Burp(unittest.TestCase):
    """Where Burp Suite is looked for."""

    def test_find(self):
        with tempfile.TemporaryDirectory() as d:
            home, system = pathlib.Path(d, "home"), pathlib.Path(d, "system")

            def add(path):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
                return path

            self.assertIsNone(sealed.burp(home, system))
            own = home / "BurpSuiteCommunity"
            jar = add(own / "burpsuite_community.jar")
            self.assertIsNone(sealed.burp(home, system))   # there is no Java for it
            java = add(own / "jre/bin/java")
            self.assertEqual(sealed.burp(home, system), (jar, java, None))
            store = home / ".local/share/flatpak/app/net.portswigger.BurpSuite-Community/current/active/files"
            jar = add(store / "extra/BurpSuiteCommunity/burpsuite.jar")
            java, icon = add(store / "jre/bin/java"), add(store / "share/icons/hicolor/128x128/apps/burp.png")
            self.assertEqual(sealed.burp(home, system), (jar, java, icon))
            java = add(system / "usr/bin/java")
            self.assertEqual(sealed.burp(home, system), (jar, java, icon))


class Look(Base):
    def test_recent_files_stay_behind(self):
        user, target = self.root / "user", self.root / "look"
        (user / ".config").mkdir(parents=True)
        target.mkdir()
        (user / ".config/kdeglobals").write_text(
            "[General]\nColorScheme=ValconDark\nLastUsedFile=/home/me/birch.txt\n[KFileDialog Settings]\nRecent Files[$e]=birch.txt\n[Colors:Window]\nBackgroundNormal=1,2,3\n")
        (user / ".config/konsolerc").write_text("[Desktop Entry]\nDefaultProfile=A.profile\n[Recent Files]\nFile1=birch\n")
        (user / ".bash_history").write_text("birch")
        keys = user / ".local/share/kxmlgui5/konsole/konsoleui.rc"   # the terminal's shortcuts
        keys.parent.mkdir(parents=True)
        keys.write_text('<Action name="new-tab" shortcut="Ctrl+T"/>')
        sealed.copy_look(target, user)
        text = "".join(p.read_text() for p in target.rglob("*") if p.is_file())
        self.assertIn("ColorScheme=ValconDark", text)
        self.assertIn("DefaultProfile=A.profile", text)
        self.assertIn('shortcut="Ctrl+T"', text)
        self.assertNotIn("birch", text)


@unittest.skipUnless(SCREEN, "needs a KWin session")
class OnScreen(Base):
    @staticmethod
    def connect(display):
        """A connection to KWin, and the {name: number} of everything that it offers there."""
        c, found, data = socket.socket(socket.AF_UNIX), {}, b""
        c.settimeout(10)
        c.connect(os.path.join(os.environ["XDG_RUNTIME_DIR"], display))
        c.sendall(struct.pack("=IIIIII", 1, 12 << 16 | 1, 2, 1, 12 << 16, 3))   # get_registry, then sync
        while True:
            for sender, event, message in filter.messages(data):
                data = data[len(message):]
                if sender == 3:
                    return c, found
                if (sender, event) == (2, 0):
                    number, name = filter.offer(message)
                    found[name.decode()] = number
            data += c.recv(65536)

    def test_shielded_connection(self):
        """Through the workspace's connection, KWin does not offer what a spy would need."""
        self.space.open()
        path = str(self.space.runtime / "screen")
        found = []
        for display in (SCREEN, path):
            c, names = self.connect(display)
            c.close()
            found.append(set(names))
        normal, shielded = found
        print("\nkept away:", *sorted(normal - shielded), file=sys.stderr)
        self.assertIn("xdg_wm_base", shielded)
        self.assertIn("zwlr_data_control_manager_v1", normal - shielded)   # reads the clipboard in the background
        self.assertLessEqual(shielded, {name.decode() for name in filter.ALLOWED})

    @unittest.skipUnless(os.access("/usr/lib/valcon-recon/xwayland-satellite", os.X_OK), "needs valcon-xwayland-satellite")
    def test_older_programs(self):
        """A stand-in for Burp Suite reaches an X server, which belongs to this workspace alone."""
        java = self.root / "BurpSuite/jre/bin/java"
        java.parent.mkdir(parents=True)
        java.write_text("#!/usr/bin/python3\n" + textwrap.dedent("""
            import os, pathlib, socket, struct, sys, time
            with socket.socket(socket.AF_UNIX) as s:
                s.connect("/tmp/.X11-unix/X" + os.environ["DISPLAY"][1:])
                s.sendall(struct.pack("<cxHHHHxx", b"l", 11, 0, 0, 0))
                answer = s.recv(1)      # 1: welcome
                pathlib.Path("/client/work/x11").write_text(f"{answer[0]} {sys.argv[2]}")
                time.sleep(30)
            """))
        java.chmod(0o755)
        jar = self.root / "BurpSuite/burpsuite.jar"
        jar.touch()
        with mock.patch.object(sealed, "burp", lambda: (jar, java, None)):
            self.space.open()
        self.space.start("burp")
        said, end = self.space.work / "x11", time.monotonic() + 15
        while not (said.exists() and said.read_text()) and time.monotonic() < end:
            time.sleep(.1)
        self.assertEqual(said.read_text(), "1 /run/valcon-burp/burpsuite.jar")
        sockets = pathlib.Path("/proc/net/unix").read_text()
        self.assertIn(" /tmp/.X11-unix/X77", sockets)
        self.assertNotIn("@/tmp/.X11-unix/X77", sockets)    # one without a file would be open to other accounts

    def test_unoffered_number(self):
        """A program guesses the number of something that it was not offered."""
        name = "zwlr_data_control_manager_v1"
        c, names = self.connect(SCREEN)
        c.close()
        self.space.open()
        c, _ = self.connect(str(self.space.runtime / "screen"))
        text = filter.text(name)
        with c:
            c.settimeout(3)
            c.sendall(struct.pack("=III", 2, 20 + len(text) << 16, names[name]) + text + struct.pack("=II", 1, 4)
                      + struct.pack("=III", 1, 12 << 16, 5))
            try:
                self.assertEqual(c.recv(65536), b"")   # cut off, not answered
            except ConnectionError:
                pass


if __name__ == "__main__":
    unittest.main()
