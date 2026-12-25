"""The sandbox's virtual machine: a kernel, this computer's own programs readable only, and memory.

Three programs run on this computer for it, each locked in with bubblewrap: QEMU without files,
network or screen, virtiofsd with the programs and the chosen file, and for a web page the gate.
"""
import glob
import json
import os
import re
import secrets
import shlex
import shutil
import subprocess
import tempfile
import time

HERE = os.path.dirname(os.path.realpath(__file__))
PROXY = "http://10.0.2.100:3128"
MEMORY = {"file": 2048, "page": 3072}    # MB
SPARE = 700    # MB that must stay free for the computer itself
SYSTEM = ["--ro-bind", "/usr", "/usr", "--symlink", "usr/bin", "/bin", "--symlink", "usr/sbin", "/sbin", "--symlink", "usr/lib", "/lib",
          "--symlink", "usr/lib64", "/lib64", "--ro-bind-try", "/etc/ld.so.cache", "/etc/ld.so.cache", "--ro-bind-try", "/etc/alternatives", "/etc/alternatives",
          "--proc", "/proc", "--dev", "/dev", "--tmpfs", "/tmp"]
# bubblewrap stays visible inside as process 1, so it starts without the user's environment too.
LOCKED = ["/usr/bin/env", "-i", "/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--clearenv", "--setenv", "PATH", "/usr/bin", "--setenv", "LANG", "C.UTF-8"]
# What programs need from /etc. Nothing else of it can be seen in the sandbox.
SETTINGS = ["alternatives", "dbus-1", "firefox-esr", "fonts", "gtk-3.0", "ImageMagick-7", "java-21-openjdk", "ld.so.cache", "libreoffice", "localtime",
            "magic", "mime.types", "os-release", "ssl/certs", "vulkan", "xdg"]
PEOPLE = """root:x:0:0::/root:/bin/sh
messagebus:x:100:100::/nonexistent:/bin/false
sandbox:x:1000:1000:Sandbox:/home/sandbox:/bin/bash
nobody:x:65534:65534::/nonexistent:/bin/false
"""
BROWSER = {"policies": {
    "Proxy": {"Mode": "manual", "HTTPProxy": PROXY[7:], "UseHTTPProxyForAllProtocols": True, "Locked": True},
    "DisableFirefoxStudies": True, "DisableTelemetry": True, "DisableFirefoxAccounts": True, "DontCheckDefaultBrowser": True, "NoDefaultBookmarks": True, "DisplayBookmarksToolbar": "never",
    "OverrideFirstRunPage": "", "OverridePostUpdatePage": "", "DownloadDirectory": "/home/sandbox/Downloads", "CaptivePortal": False, "NetworkPrediction": False,
    "DNSOverHTTPS": {"Enabled": False, "Locked": True},
    "Preferences": {"browser.cache.disk.enable": {"Value": False, "Status": "locked"}, "browser.privatebrowsing.autostart": {"Value": True, "Status": "locked"},
                    "network.connectivity-service.enabled": {"Value": False, "Status": "locked"}, "extensions.getAddons.cache.enabled": {"Value": False}}}}


class SandboxError(Exception):
    pass


def slow():
    """Without the processor's help a virtual machine is slow and a weaker wall, so only tests do that."""
    return os.environ.get("VALCON_SANDBOX_TEST") == "slow"


def kernel():
    """The newest kernel that has its modules, the running one first."""
    names = [os.uname().release] + sorted((os.path.basename(d) for d in glob.glob("/usr/lib/modules/*")),
                                          key=lambda n: [int(x) for x in re.findall(r"\d+", n)], reverse=True)
    for name in names:
        if os.access(f"/boot/vmlinuz-{name}", os.R_OK) and os.path.isdir(f"/usr/lib/modules/{name}"):
            return f"/boot/vmlinuz-{name}"
    raise SandboxError("Valcon's kernel was not found in /boot.")


def free_memory():
    with open("/proc/meminfo") as f:
        return int(re.search(r"MemAvailable:\s+(\d+)", f.read())[1]) // 1024


def memory(kind):
    """How much memory the machine gets: less than usual on a small computer, and never what is not there."""
    free = free_memory() - SPARE
    if free < MEMORY[kind] * 2 // 3:
        raise SandboxError(f"The sandbox needs {(MEMORY[kind] * 2 // 3 + SPARE + 99) // 100 / 10:g} GB of free memory, and {max(free + SPARE, 0) / 1000:.1f} GB is free. Close a program and try again.")
    return min(free, MEMORY[kind])


def check():
    if slow():
        return
    if not os.path.exists("/dev/kvm"):
        raise SandboxError("The sandbox needs the processor's virtualization, and it is off. Turn it on in the computer's firmware settings (Intel VT-x or AMD SVM). "
                           "If Valcon itself runs in VMware or VirtualBox, turn on nested virtualization for its machine.")
    if not os.access("/dev/kvm", os.R_OK | os.W_OK):
        raise SandboxError("This account may not use virtual machines. Sign in at the computer itself.")


def keyboard():
    """The user's keyboard layout, as KDE has it, otherwise as the system has it."""
    def ask(key):
        done = subprocess.run(["kreadconfig6", "--file", "kxkbrc", "--group", "Layout", "--key", key], capture_output=True, text=True)
        return done.stdout.strip().split(",")[0]
    try:
        found = {"LAYOUT": ask("LayoutList"), "VARIANT": ask("VariantList"), "OPTIONS": ask("Options")}
    except OSError:
        found = {}
    if not found.get("LAYOUT"):
        try:
            with open("/etc/default/keyboard") as f:
                system = dict(line.strip().split("=", 1) for line in f if line.startswith("XKB"))
        except OSError:
            system = {}
        found = {k: "".join(shlex.split(system.get("XKB" + k, ""))) for k in ("LAYOUT", "VARIANT", "OPTIONS")}
    return {k: v if re.fullmatch(r"[\w,:()-]*", v) else "" for k, v in found.items()}


def look():
    """The user's colors, fonts and icons, so that programs look the same inside. The file also holds
    recent folders, so only the parts about the look are passed on."""
    home = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    kept = []
    for path in (f"{home}/kdedefaults/kdeglobals", f"{home}/kdeglobals"):
        try:
            with open(path, errors="replace") as f:
                parts = re.split(r"^(?=\[)", f.read(), flags=re.M)
        except OSError:
            continue
        kept += [p.rstrip() + "\n\n" for p in parts if re.match(r"\[(General|KDE|Icons|WM|Colors:|ColorEffects:)", p)]
    text = "".join(kept)
    if "[Colors:Window]" not in text:
        with open("/etc/xdg/kdeglobals", errors="replace") as f:
            names = re.findall(r"^ColorScheme=(\w+)$", f.read() + "\n" + text, re.M)
        try:
            with open(f"/usr/share/color-schemes/{names[-1]}.colors", errors="replace") as f:
                text += "\n" + "\n".join(p.rstrip() + "\n" for p in re.split(r"^(?=\[)", f.read(), flags=re.M) if p.startswith("[Color"))
        except (OSError, IndexError):
            pass
    return text


def frame(kdeglobals):
    """Title bars in the user's colors, for the window manager inside."""
    def color(name, otherwise):
        found = re.search(r"^\[Colors:Window\]$(?:\n(?!\[).*)*?\n" + name + r"=(\d+),(\d+),(\d+)", kdeglobals, re.M)
        return "#" + "".join(f"{min(int(n), 255):02x}" for n in found.groups()) if found else otherwise
    back, text, faint = color("BackgroundNormal", "#0f131b"), color("ForegroundNormal", "#e8ebf0"), color("ForegroundInactive", "#8e9bad")
    return f"""border.width: 1
window.active.border.color: {faint}
window.inactive.border.color: {back}
window.active.title.bg.color: {back}
window.inactive.title.bg.color: {back}
window.active.label.text.color: {text}
window.inactive.label.text.color: {faint}
window.active.button.unpressed.image.color: {text}
window.inactive.button.unpressed.image.color: {faint}
window.button.width: 32
window.button.height: 30
osd.bg.color: {back}
osd.border.color: {faint}
osd.label.text.color: {text}
"""


class Machine:
    """One sandbox. target is a file, a folder or a web address."""
    first = "/usr/lib/valcon-sandbox/guest-init"    # the first program inside; the tests put an attack here

    def __init__(self, target, size=(1280, 800)):
        self.link = bool(re.match(r"https?://", target, re.I))
        self.target = target if self.link else os.path.realpath(target)
        if not self.link and not os.access(self.target, os.R_OK):
            raise SandboxError("This file can't be read.")
        self.size = size
        self.programs = []
        self.folder = None

    def start(self):
        check()
        size = memory("page" if self.link else "file")
        room = os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()
        for old in glob.glob(f"{room}/valcon-sandbox-*"):    # left by a sandbox that was killed
            if not os.path.exists(f"/proc/{old.split('-')[-2]}"):
                shutil.rmtree(old, ignore_errors=True)
        self.folder = tempfile.mkdtemp(prefix=f"valcon-sandbox-{os.getpid()}-", dir=room)
        os.mkdir(f"{self.folder}/etc")
        os.mkdir(f"{self.folder}/sockets")
        try:
            self._share()
            if self.link:
                self._run("gate", [*LOCKED, "--share-net", *SYSTEM, "--bind", self.path("sockets"), "/run/sandbox",
                                   *(x for f in ("resolv.conf", "nsswitch.conf", "hosts", "gai.conf") for x in ("--ro-bind-try", os.path.realpath(f"/etc/{f}"), f"/etc/{f}")),
                                   "--ro-bind-try", "/run/systemd/resolve", "/run/systemd/resolve",
                                   f"{HERE}/gate", "/run/sandbox/gate"], "gate")
            self._qemu(size)
        except BaseException:
            self.stop()
            raise

    def path(self, name):
        return f"{self.folder}/{name}"

    def _run(self, name, command, socket):
        with open(self.path(name + ".log"), "wb") as log:
            program = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        self.programs.append(program)
        end = time.monotonic() + 20
        while not os.path.exists(self.path(f"sockets/{socket}")):
            if program.poll() is not None or time.monotonic() > end:
                raise SandboxError(f"A part of the sandbox did not start ({name}). {self._words(name)}")
            time.sleep(.02)

    def _words(self, name):
        with open(self.path(name + ".log"), errors="replace") as f:
            lines = f.read().strip().splitlines()
        return lines[-1][:300] if lines else ""

    def _write(self, name, text):
        with open(self.path(f"etc/{name}"), "w", encoding="utf-8", errors="surrogateescape") as f:    # a file's name can be any bytes
            f.write(text)

    def _share(self):
        """The machine's root folder, put together from binds and served readable only."""
        root = ["--dir", "/machine", "--ro-bind", "/usr", "/machine/usr"]
        for name, to in (("bin", "usr/bin"), ("sbin", "usr/sbin"), ("lib", "usr/lib"), ("lib64", "usr/lib64")):
            root += ["--symlink", to, f"/machine/{name}"]
        for name in ("etc", "etc/ssl", "etc/firefox", "etc/firefox/policies", "etc/valcon-look", "etc/labwc", "proc", "sys", "dev", "run", "tmp", "var", "home", "root"):
            root += ["--dir", f"/machine/{name}"]
        for name in SETTINGS:
            root += ["--ro-bind-try", f"/etc/{name}", f"/machine/etc/{name}"]

        if self.link:
            inside = self.target
        else:
            name = os.path.basename(self.target) or "Files"
            root += ["--dir", "/machine/files", "--ro-bind", self.target, f"/machine/files/{name}"]
            inside = f"/home/sandbox/Files/{name}"
        self._write("passwd", PEOPLE)
        with open("/etc/group") as f:
            groups = [line.split(":")[:3] for line in f]
        self._write("group", "".join(f"{n}:{x}:{number}:{'sandbox' if n in ('video', 'input', 'render') else ''}\n" for n, x, number in groups if number != "1000") + "sandbox:x:1000:\n")
        self._write("machine-id", secrets.token_hex(16) + "\n")
        self._write("hosts", "127.0.0.1 localhost sandbox\n")
        self._write("nsswitch.conf", "passwd: files\ngroup: files\nhosts: files\n")
        self._write("mtab", "")
        colors = look()
        self._write("kdeglobals", colors)
        self._write("themerc-override", frame(colors))
        self._write("policies.json", json.dumps(BROWSER))
        settings = {"ONLINE": str(int(self.link)), "PROXY": PROXY if self.link else "", "OPEN": inside, "LANGUAGE_CODE": os.environ.get("LANG", "C.UTF-8"), **keyboard()}
        self._write("valcon-sandbox", "".join(f"{k}={shlex.quote(v)}\n" for k, v in settings.items()))
        for name in ("passwd", "group", "machine-id", "hosts", "nsswitch.conf", "mtab", "valcon-sandbox"):
            root += ["--ro-bind", self.path(f"etc/{name}"), f"/machine/etc/{name}"]
        root += ["--ro-bind", self.path("etc/policies.json"), "/machine/etc/firefox/policies/policies.json",
                 "--ro-bind", self.path("etc/kdeglobals"), "/machine/etc/valcon-look/kdeglobals",
                 "--ro-bind", f"{HERE}/rc.xml", "/machine/etc/labwc/rc.xml", "--ro-bind", self.path("etc/themerc-override"), "/machine/etc/labwc/themerc-override"]
        # The user's own files belong to the sandbox's user, so that they can be changed there. All others belong to root.
        owners = []
        for kind, own in (("uid", os.getuid()), ("gid", os.getgid())):
            for rule in (f"squash-host:0:0:{own}", f"host:{own}:1000:1", f"squash-host:{own + 1}:0:{2 ** 32 - 2 - own}"):
                owners += [f"--translate-{kind}", rule]
        self._run("files", [*LOCKED, *SYSTEM, *root, "--bind", self.path("sockets"), "/run/sandbox", "--cap-drop", "ALL",
                            "/usr/libexec/virtiofsd", "--shared-dir", "/machine", "--socket-path", "/run/sandbox/files", "--sandbox", "none", "--readonly",
                            "--cache", "always", "--no-announce-submounts", *owners, "--log-level", "error"], "files")

    def _qemu(self, size):
        cores = min(4, os.cpu_count() or 1)
        width, height = self.size
        where = kernel()
        command = [*LOCKED, *SYSTEM, "--ro-bind", where, "/run/kernel", "--bind", self.path("sockets"), "/run/sandbox"]
        if not slow():
            command += ["--dev-bind", "/dev/kvm", "/dev/kvm"]
        command += ["/usr/bin/qemu-system-x86_64", "-name", "Valcon Sandbox", "-nodefaults", "-no-user-config", "-no-reboot", "-machine", "q35,memory-backend=memory,vmport=off,smbus=off,sata=off,usb=off",
                    *(["-accel", "tcg,thread=multi", "-cpu", "max"] if slow() else ["-accel", "kvm", "-cpu", "host,-vmx,-svm"]),
                    "-smp", str(cores), "-m", str(size), "-object", f"memory-backend-memfd,id=memory,size={size}M,share=on",
                    "-sandbox", "on,obsolete=deny,resourcecontrol=deny" + ("" if self.link else ",elevateprivileges=deny,spawn=deny"),    # with a page, QEMU starts the relay for each connection
                    "-kernel", "/run/kernel", "-append", f"root=machine rootfstype=virtiofs ro init={self.first} console=ttyS0 quiet panic=-1 mitigations=auto",
                    "-chardev", "socket,id=files,path=/run/sandbox/files", "-device", "vhost-user-fs-pci,chardev=files,tag=machine",
                    "-device", f"virtio-gpu-pci,xres={width},yres={height}", "-device", "virtio-keyboard-pci", "-device", "virtio-tablet-pci",
                    "-device", "virtio-rng-pci", "-device", "virtio-balloon-pci,free-page-reporting=on",
                    "-chardev", "stdio,id=words,signal=off", "-serial", "chardev:words", "-display", "none", "-vnc", "unix:/run/sandbox/screen,share=force-shared"]
        if self.link:
            command += ["-netdev", f"user,id=net,restrict=on,ipv6=off,guestfwd=tcp:{PROXY[7:]}-cmd:/usr/lib/valcon-sandbox/relay", "-device", "virtio-net-pci,netdev=net"]
        self._run("machine", command, "screen")

    def running(self):
        return bool(self.programs) and all(p.poll() is None for p in self.programs)

    def problem(self):
        """The machine's last words, for the case that it stopped by itself too early."""
        return self._words("machine") if self.folder else ""

    def stop(self):
        for program in reversed(self.programs):
            if program.poll() is None:
                program.kill()
            program.wait()
        self.programs = []
        if self.folder:
            shutil.rmtree(self.folder, ignore_errors=True)
            self.folder = None
