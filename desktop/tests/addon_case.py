"""What the add-ons' tests share. They change packages and accounts, so they only run in containers.py's containers."""
import os
import pathlib
import signal
import subprocess
import tempfile
import threading
import time
import unittest
from unittest import mock


def sh(command, **options):
    return subprocess.run(command, shell=True, capture_output=True, text=True, **options)


def snapshot():
    """Everything an add-on may change, except apt's own logs and caches."""
    return {
        "packages": sh("dpkg-query -W -f '${binary:Package} ${Version} ${db:Status-Abbrev}\\n'").stdout,
        "manual": sh("apt-mark showmanual").stdout,
        "architectures": sh("dpkg --print-foreign-architectures").stdout,
        "accounts": sh("cat /etc/passwd /etc/group; ls /home").stdout,
        "settings": sh("find /etc /usr/local /var/lib/valcon-* -type f ! -name '*-' ! -name ld.so.cache"
                       " -exec sha256sum {} + | sort -k2; find /etc -type l -printf '%p -> %l\\n' | sort").stdout,
        "other places": sh("dpkg-divert --list; ls -d /opt/* /usr/src/* /var/lib/dkms /lib/modules/*/updates /boot/*").stdout,
    }


# Where programs ask KDE to keep the computer awake, or the screen too.
POWER = {"org.freedesktop.PowerManagement.Inhibit": "/org/freedesktop/PowerManagement/Inhibit", "org.freedesktop.ScreenSaver": "/ScreenSaver"}


class ContainerCase(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        assert pathlib.Path("/.dockerenv").exists(), "run this only in a throwaway container"

    def folder(self):
        return pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))

    def power_service(self):
        """Stand in for KDE's power service on a session bus of its own. Returns the list of what happens to it."""
        from gi.repository import Gio, GLib
        from valcon_apps import awake
        happened, owned = [], []
        bus, loop = Gio.TestDBus.new(Gio.TestDBusFlags.NONE), GLib.MainLoop.new(GLib.MainContext.new(), False)
        bus.up()  # from here on, this is the session bus of this program
        self.addCleanup(bus.stop)
        self.addCleanup(awake.bus.cache_clear)

        def answer(own, sender, _path, _interface, method, arguments, call):
            happened.append((method, *arguments.unpack()))
            if method == "Inhibit":  # KDE takes it back when the connection that it came from closes
                Gio.bus_watch_name_on_connection(own, sender, Gio.BusNameWatcherFlags.NONE, None, lambda *_: happened.append("Taken back"))
            call.return_value(GLib.Variant("(u)", (7,)) if method == "Inhibit" else None)

        def begin(own):
            for number in owned:
                Gio.bus_unown_name(number)
            owned[:] = [Gio.bus_own_name_on_connection(own, name, Gio.BusNameOwnerFlags.NONE, lambda *_: ready.release(), None)
                        for name in POWER]

        def serve():
            loop.get_context().push_thread_default()
            own = Gio.DBusConnection.new_for_address_sync(
                bus.get_bus_address(), Gio.DBusConnectionFlags.AUTHENTICATION_CLIENT | Gio.DBusConnectionFlags.MESSAGE_BUS_CONNECTION, None, None)
            for name, path in POWER.items():
                interface = Gio.DBusNodeInfo.new_for_xml(f"""<node><interface name="{name}">
                    <method name="Inhibit"><arg type="s" direction="in"/><arg type="s" direction="in"/><arg type="u" direction="out"/></method>
                    <method name="UnInhibit"><arg type="u" direction="in"/></method></interface></node>""").interfaces[0]
                own.register_object(path, interface, answer, None, None)
            begin(own)
            # Call this to let it start again, like KDE does after a crash.
            self.power_starts_again = lambda: loop.get_context().invoke_full(GLib.PRIORITY_DEFAULT, begin, own)
            loop.run()

        ready = threading.Semaphore(0)
        threading.Thread(target=serve, daemon=True).start()
        self.addCleanup(loop.quit)
        for _ in POWER:
            self.assertTrue(ready.acquire(timeout=20))
        return happened


class AddonCase(ContainerCase):
    def setUp(self):
        self.before = snapshot()

    def works(self, result):
        self.assertEqual(result.returncode, 0, result.stdout[-3000:] + result.stderr)
        return result.stdout

    def same_as(self, before):
        after = snapshot()
        for key in before:
            self.assertEqual(set(before[key].splitlines()) ^ set(after[key].splitlines()), set(), key)

    def cut_short(self, *command, after, word="Unpacking", secret=""):
        """Start command and kill it once it has said this about that many packages, as a power failure would."""
        with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, start_new_session=True) as process:
            process.stdin.write(secret)
            process.stdin.close()
            for line in process.stdout:
                after -= line.startswith(word)
                if not after:
                    subprocess.run(["pkill", "-KILL", "--session", str(process.pid)])
                    break
        self.assertEqual(process.returncode, -signal.SIGKILL)


class WindowCase(ContainerCase):
    """Uses a window like a person would, on a display that nobody sees. A script stands in for the commands behind it."""

    def setUp(self):
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
        from PySide6.QtWidgets import QApplication
        self.app = QApplication.instance() or QApplication(["test"])
        self.place = self.folder()
        self.place.chmod(0o755)
        self.tool = self.place / "tool"
        self.answers("")
        self.enterContext(mock.patch("valcon_apps.scene.AS_ROOT", "env"))

    def answers(self, *lines, code=0, then=""):
        """What the stand-in says and does when the window starts it."""
        self.tool.write_text(f"""#!/bin/sh
            [ -t 0 ] || cat > {self.place}/secret
            echo "$@" >> {self.place}/called\ncat <<'EOF'\n{chr(10).join(lines)}\nEOF\n{then}\nexit {code}\n""")
        self.tool.chmod(0o755)

    def called(self):
        """How the stand-in was started since the last question, and what it was told in secret."""
        told = []
        for name in ("called", "secret"):
            path = self.place / name
            told.append(path.read_text().strip() if path.exists() else "")
            path.unlink(missing_ok=True)
        return told

    def parts(self, kind):
        return [part for part in self.window.findChildren(kind) if part.isVisible()]

    def reads(self):
        """All words that the window shows now."""
        from PySide6.QtWidgets import QAbstractButton, QLabel
        return "\n".join(getattr(part, "full", None) or part.text() for part in self.parts(QLabel) + self.parts(QAbstractButton))

    def button(self, name):
        """The button with this name, which is its text if it has no other name for screen readers."""
        from PySide6.QtWidgets import QAbstractButton
        found = [part for part in self.parts(QAbstractButton) if (part.accessibleName() or part.text()) == name]
        self.assertTrue(found, f"{name} is not in: {self.reads()}")
        return found[0]

    def press(self, name):
        self.assertTrue(self.button(name).isEnabled(), name)
        self.button(name).click()

    def write(self, name, text):
        from PySide6.QtWidgets import QLineEdit
        field, = (part for part in self.parts(QLineEdit) if part.accessibleName() == name)
        field.setText(text)
        return field

    def until(self, what, seconds=20):
        """Let the window work until this is true, or until it shows this text."""
        end = time.monotonic() + seconds
        while not (what in self.reads() if isinstance(what, str) else what()):
            self.assertLess(time.monotonic(), end, f"{what} did not come. The window shows: {self.reads()}")
            self.app.processEvents()
            time.sleep(.005)
