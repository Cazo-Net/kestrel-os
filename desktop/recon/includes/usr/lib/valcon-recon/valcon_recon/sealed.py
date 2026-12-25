"""Client mode: a client's own terminal, browser and files, in a sandbox that holds nothing else.

It uses the client folders of Recon and the assistant. NAME/home becomes the home folder in the
workspace. The rest of NAME is at /client and can only be read there, except work/, so that a
program that was taken over cannot change the scope, the log or the findings.

Everything that a client's programs could have written is hostile here. This code never writes
into NAME/home or NAME/work: a link in there could lead it to another file.
"""
import configparser
import ctypes
import hashlib
import json
import os
import re
import select
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

from valcon_ai.engagement import Engagement
from valcon_ai.text import line

from .space import hold

LIB = Path("/usr/lib/valcon-recon")
OUTSIDE = ("valcon-ai", "valcon-backup", "valcon-client", "valcon-netscan", "valcon-recon", "valcon-vault")   # what the workspace must not run itself
# The system's own programs first: Security mode puts its own Firefox in /usr/local, for use outside a workspace.
PATHS = {"PATH": "/usr/bin:/bin:/usr/sbin:/sbin:/usr/local/bin:/usr/local/sbin", "XDG_DATA_DIRS": "/usr/share:/usr/local/share"}
PASS = re.compile(r"LANG|LANGUAGE|LC_[A-Z]+|TZ|XCURSOR_[A-Z]+|QT_SCALE_FACTOR|PLASMA_USE_QT_SCALING")
# The user's look goes along. The same files also hold lists of recent files, which must not.
LOOK = {"kdeglobals": r"General|KDE|Icons|WM|Colors:\w+|ColorEffects:\w+", "konsolerc": r"Desktop Entry|KonsoleWindow|TabBar|SplitView"}
LOOK_FILES = (".config/kdedefaults", ".config/valcon/terminal.conf", ".config/gtk-3.0/settings.ini", ".config/gtk-4.0/settings.ini",
              ".local/share/konsole", ".local/share/kxmlgui5/konsole", ".local/share/color-schemes")
LOOK_NOT = re.compile(r"Recent|History|LastUsed|Url|Path|(?<!Pro)File", re.I)


def no_abstract_sockets():
    """Cut the sandbox off from sockets that have a name but no file, because those get past a mount namespace.

    The network is shared, so without this a program could still find the desktop's X server.
    Landlock does it, from Linux 6.12 on. This runs between fork and exec, and an error stops the start.
    """
    rules = (ctypes.c_uint64 * 3)(0, 0, 1)   # no file rules, no network rules, LANDLOCK_SCOPE_ABSTRACT_UNIX_SOCKET
    f = LIBC.syscall(444, rules, ctypes.sizeof(rules), 0)
    if f < 0 or LIBC.prctl(38, 1, 0, 0, 0) or LIBC.syscall(446, f, 0):
        raise OSError(ctypes.get_errno(), "Landlock")
    os.close(f)


LIBC = ctypes.CDLL(None, use_errno=True)


def burp(home=None, system=Path("/")):
    """Burp Suite on this computer, from Valcon Store or its maker's installer: its jar, a Java for it, and its icon. Or None."""
    home = home or Path.home()
    java = system / "usr/bin/java"
    found = []      # Professional sorts before Community
    for base in (home / ".local/share/flatpak", system / "var/lib/flatpak"):
        for files in sorted(base.glob("app/net.portswigger.BurpSuite-*/current/active/files"), reverse=True):
            found.append((files.glob("extra/**/burpsuite*.jar"), (java, files / "jre/bin/java"), files.glob("share/icons/**/*.png")))
    for base in (home, system / "opt"):
        for folder in sorted(base.glob("BurpSuite*"), reverse=True):
            found.append((folder.glob("burpsuite*.jar"), (folder / "jre/bin/java", java), folder.glob(".install4j/*.png")))
    for jars, javas, icons in found:
        jar, own = next(jars, None), next((j for j in javas if j.exists()), None)
        if jar and own:
            return jar, own, next(icons, None)
    return None


def copy_look(target, home=None):
    """Copy the user's theme and terminal settings to a new folder, laid out like a home folder."""
    home = home or Path.home()
    for name, groups in LOOK.items():
        old, new = configparser.RawConfigParser(strict=False, delimiters=("=",)), configparser.RawConfigParser(delimiters=("=",))
        old.optionxform = new.optionxform = str
        try:
            old.read(home / ".config" / name)
        except (configparser.Error, UnicodeError):
            continue
        for group in old.sections():
            if re.fullmatch(groups, group):
                new[group] = {k: v for k, v in old[group].items() if not LOOK_NOT.search(k)}
        (target / ".config").mkdir(exist_ok=True)
        with open(target / ".config" / name, "w") as f:
            new.write(f, space_around_delimiters=False)
    for name in LOOK_FILES:
        if (home / name).is_dir():
            shutil.copytree(home / name, target / name, dirs_exist_ok=True)
        elif (home / name).is_file():
            (target / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(home / name, target / name)


# Each client's browser is a new one, so it skips the welcome pages. It also reports nothing to Mozilla about its use.
FIREFOX = Path("/etc/firefox-esr/firefox-esr.js")
BROWSER = """
pref("browser.aboutwelcome.enabled", false);
pref("startup.homepage_welcome_url", "");
pref("browser.startup.homepage_override.mstone", "ignore");
pref("datareporting.policy.dataSubmissionEnabled", false);
"""


class Sealed(Engagement):
    """A client's workspace. open() starts it empty, start() opens a program in it, close() ends everything in it."""

    process = screen = runtime = None

    def __init__(self, folder):
        super().__init__(folder)
        self.home, self.inbox = self.folder / "home", self.folder / "inbox"
        for d in (self.home, self.inbox):
            d.mkdir(mode=0o700, exist_ok=True)
        self.lock = hold(self.folder / ".client-lock", f"The workspace of {self.scope.client} is already open")

    def wrap(self, argv):
        """The sandbox around argv. The home folder in it has the usual path, but is this client's."""
        bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
        if not bwrap:
            raise OSError("bubblewrap is not installed, so the workspace cannot be sealed")
        home, run = str(Path.home()), f"/run/user/{os.getuid()}"
        args = [bwrap, "--unshare-user", "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup-try",
                "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
                "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc", "--ro-bind-try", "/opt", "/opt",
                "--dev", "/dev", "--dev-bind-try", "/dev/dri", "/dev/dri", "--proc", "/proc",
                "--tmpfs", "/tmp", "--tmpfs", "/var/tmp", "--ro-bind-try", "/var/cache/fontconfig", "/var/cache/fontconfig"]
        for link in ("bin", "sbin", "lib", "lib64"):
            args += ["--symlink", f"usr/{link}", f"/{link}"]
        for part in ("block", "bus", "class", "dev", "devices"):   # for the graphics card
            args += ["--ro-bind-try", f"/sys/{part}", f"/sys/{part}"]
        dns = os.path.realpath("/etc/resolv.conf")
        if dns.startswith("/run/"):
            args += ["--ro-bind-try", dns, dns]
        for name in OUTSIDE:
            if Path("/usr/bin", name).exists():
                args += ["--ro-bind", str(LIB / "outside.sh"), f"/usr/bin/{name}"]
        args += ["--perms", "0700", "--tmpfs", run, "--ro-bind", str(self.runtime / "look"), "/run/valcon-look",
                 "--ro-bind", str(LIB / "inside.sh"), "/run/valcon-inside", "--ro-bind", str(LIB / "bus.conf"), "/run/valcon-bus.conf"]
        if FIREFOX.is_file():
            args += ["--ro-bind", str(self.runtime / "firefox.js"), str(FIREFOX)]
        if self.screen:
            args += ["--bind", str(self.runtime / "screen"), f"{run}/wayland-0"]
        if found := burp():
            jar, java, _ = (p and p.resolve() for p in found)
            args += ["--ro-bind", str(jar.parent), "/run/valcon-burp", "--setenv", "BURP_JAR", f"/run/valcon-burp/{jar.name}"]
            if java.is_relative_to("/usr"):
                args += ["--setenv", "BURP_JAVA", "/usr/bin/java"]
            else:
                args += ["--ro-bind", str(java.parent.parent), "/run/valcon-java", "--setenv", "BURP_JAVA", "/run/valcon-java/bin/java"]
        # Nothing may come after the home folder: a link in it could send a later mount somewhere else.
        args += ["--ro-bind", str(self.folder), "/client", "--bind", str(self.work), "/client/work"]
        for name in ("home", "tool-home", "vaults"):
            if (self.folder / name).is_dir():
                args += ["--tmpfs", f"/client/{name}"]
        args += ["--bind", str(self.home), home]
        env = {k: v for k, v in os.environ.items() if PASS.fullmatch(k)} | {
            **PATHS, "HOME": home, "USER": os.environ.get("USER", "user"), "LOGNAME": os.environ.get("USER", "user"),
            "SHELL": "/bin/bash", "XDG_RUNTIME_DIR": run, "WAYLAND_DISPLAY": "wayland-0", "XDG_SESSION_TYPE": "wayland",
            "XDG_CURRENT_DESKTOP": "KDE", "KDE_FULL_SESSION": "true", "KDE_SESSION_VERSION": "6", "XDG_MENU_PREFIX": "plasma-",
            "XDG_CONFIG_DIRS": f"{home}/.config/kdedefaults:/etc/xdg", "VALCON_CLIENT": self.short}
        for name, value in env.items():
            args += ["--setenv", name, value]
        return [*args, "--chdir", "/", "--", *argv]

    @property
    def short(self):
        """The client's name for titles, without what Konsole or KWin could read as something else."""
        return re.sub(r"[^\w .&+-]", "", line(self.scope.client, 40)).strip() or self.folder.name

    def open(self, screen=True):
        """Start the workspace. screen=False is for tests that open no windows."""
        name = "valcon-client-" + hashlib.sha256(os.fsencode(self.folder)).hexdigest()[:16]
        self.runtime = Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / name
        shutil.rmtree(self.runtime, ignore_errors=True)   # we hold the lock, so it is left from a crash
        self.runtime.mkdir(mode=0o700)
        try:
            (self.runtime / "look").mkdir()
            copy_look(self.runtime / "look")
            if FIREFOX.is_file():
                (self.runtime / "firefox.js").write_text(FIREFOX.read_text() + BROWSER)
            if screen:
                self.screen = self.launch([sys.executable, "-I", "-S", str(LIB / "valcon_recon/screen.py"), str(self.runtime / "screen"),
                                           "valcon-client", self.folder.name])
            self.process = self.launch(self.wrap(["/run/valcon-inside"]), preexec_fn=no_abstract_sockets, env={})   # bubblewrap stays inside, where its environment can be read
        except (OSError, subprocess.SubprocessError) as e:
            self.end()
            raise OSError(str(e)) from None
        self.log("workspace opened")

    @staticmethod
    def launch(argv, **how):
        """Start a helper that says when it is ready, and that ends when its input closes."""
        p = subprocess.Popen(argv, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True, **how)
        # Something that a program left in the client's home folder could keep it waiting for ever.
        if not select.select([p.stdout], [], [], 20)[0] or p.stdout.readline() != b"ready\n":
            p.kill()
            why = line(p.communicate()[1].decode(errors="replace"), 300)
            raise OSError("the workspace did not start: " + (why or "it did not answer"))
        return p

    def start(self, app):
        """Open terminal, browser, files, zap or burp. Raises OSError if the workspace has ended."""
        self.process.stdin.write(app.encode() + b"\n")
        self.process.stdin.flush()

    def add(self, paths):
        """Copy files of the user into inbox/, which the workspace can read and not change. Returns how many."""
        for path in map(Path, paths):
            # O_NONBLOCK so a pipe or device left in the user's way cannot hang the window; a folder or special file is refused.
            old = open(os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC), "rb")
            with old:
                if not stat.S_ISREG(os.fstat(old.fileno()).st_mode):
                    raise OSError(f"{path.name} is not a file.")
                os.set_blocking(old.fileno(), True)
                n, target = 1, self.inbox / path.name
                while target.exists() or target.is_symlink():
                    n += 1
                    target = self.inbox / f"{path.stem}-{n}{path.suffix}"
                with open(target, "xb") as new:
                    shutil.copyfileobj(old, new)
        self.log("files added", files=[p.name for p in map(Path, paths)])
        return len(paths)

    def end(self):
        """End every program in the workspace: ask first, then make sure."""
        for p in filter(None, (self.process, self.screen)):   # the screen last, so that programs can still save and close
            try:
                p.stdin.close()
            except OSError:
                pass
            try:
                p.wait(8)
            except subprocess.TimeoutExpired:
                p.kill()   # --die-with-parent and the process namespace take the rest along
                p.wait()
            p.stdout.close()
            p.stderr.close()
        if self.runtime:
            shutil.rmtree(self.runtime, ignore_errors=True)
        self.process = self.screen = self.runtime = None

    def close(self):
        if self.process:
            self.end()
            self.log("workspace closed")
        self.lock.close()


class Desk:
    """A virtual desktop with the client's name, so that it is clear whose windows these are."""

    KWIN = ("org.kde.KWin", "/VirtualDesktopManager", "org.kde.KWin.VirtualDesktopManager")

    def __init__(self, name):
        self.before = self.read("current")
        self.id = self.find(name)
        if not self.id:
            self.call("createDesktop", "us", "99", name)   # KWin puts it at the end
            self.id = self.find(name)
        self.go(self.id)

    @staticmethod
    def bus(*args):
        try:
            return subprocess.run(["busctl", "--user", "--json=short", *args], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.TimeoutExpired):
            return ""

    def read(self, name):
        try:
            return json.loads(self.bus("get-property", *self.KWIN, name))["data"]
        except (ValueError, KeyError):
            return None

    def call(self, *args):
        self.bus("call", *self.KWIN, *args)

    def find(self, name):
        return next((d[1] for d in self.read("desktops") or () if d[2] == name), None)

    def go(self, desktop):
        if desktop:
            self.bus("set-property", *self.KWIN, "current", "s", desktop)

    def in_front(self):
        return bool(self.id) and self.read("current") == self.id

    def close(self):
        if self.id:
            if self.in_front():
                self.go(self.before)
            self.call("removeDesktop", "s", self.id)
            self.id = None


def forget_clipboard():
    """What was copied for one client must not be pasted for the next."""
    for method in ("clearClipboardHistory", "clearClipboardContents"):
        Desk.bus("call", "org.kde.klipper", "/klipper", "org.kde.klipper.klipper", method)
