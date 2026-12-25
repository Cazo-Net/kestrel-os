"""Private browsing over Tor: Firefox with a throwaway profile, in a sandbox without a network.

The only way out of the sandbox is one socket that leads to Tor, so a page, an add-on or a
wrong setting can't reach the network directly, not even for a DNS lookup. Tor runs only
while the browser is open, and nothing else on the computer can use it by accident.
"""
import fcntl
import json
import os
import pathlib
import re
import selectors
import shutil
import subprocess
import sys
import tempfile
import time

HOME = pathlib.Path.home()
STATE = pathlib.Path(os.environ.get("XDG_STATE_HOME") or HOME / ".local/state") / "valcon-privacy"
SAVED = HOME / "Downloads/Private browsing"
START = "/usr/share/valcon-privacy/start.html"
SOCKET = "/run/valcon-tor/socks"
PATIENCE = 120

PREFERENCES = {
    "network.proxy.type": 1,
    "network.proxy.socks": f"file://{SOCKET}",
    "network.proxy.socks_version": 5,
    "network.proxy.socks_remote_dns": True,
    "network.proxy.socks5_remote_dns": True,
    "network.proxy.no_proxies_on": "",
    "network.proxy.failover_direct": False,
    "network.trr.mode": 5,
    "network.dns.disablePrefetch": True,
    "network.dns.blockDotOnion": False,
    "network.captive-portal-service.enabled": False,
    "network.connectivity-service.enabled": False,
    "media.peerconnection.enabled": False,
    "geo.enabled": False,
    "privacy.resistFingerprinting": True,
    "privacy.resistFingerprinting.letterboxing": True,
    "dom.security.https_only_mode": True,
    "browser.startup.homepage": f"file://{START}",
    "browser.startup.page": 1,
    "browser.newtabpage.enabled": False,
    "browser.aboutwelcome.enabled": False,
    "browser.toolbars.bookmarks.visibility": "never",
    "distribution.valcon.bookmarksProcessed": True,  # leave out Valcon's bookmarks
    "browser.shell.checkDefaultBrowser": False,
    "browser.search.suggest.enabled": False,
    "browser.urlbar.suggest.searches": False,
    "browser.urlbar.quicksuggest.enabled": False,
    "browser.safebrowsing.malware.enabled": False,
    "browser.safebrowsing.phishing.enabled": False,
    "browser.safebrowsing.downloads.enabled": False,
    "app.normandy.enabled": False,
    "datareporting.healthreport.uploadEnabled": False,
    "datareporting.policy.dataSubmissionEnabled": False,
    "toolkit.telemetry.enabled": False,
    "extensions.getAddons.showPane": False,
}


class Failed(Exception):
    """Something the user should read."""


class Stopped(Exception):
    """The user gave up waiting."""


def start_tor(folder, report, stopped):
    """Start Tor and wait until it has a working path. report gets (percent, text)."""
    (STATE / "tor").mkdir(mode=0o700, parents=True, exist_ok=True)
    settings = [f"DataDirectory {STATE / 'tor'}", f"SocksPort unix:{folder / 'socks'}", "ClientOnly 1", "AvoidDiskWrites 1",
                f"__OwningControllerProcess {os.getpid()}", "Log notice stdout"]
    extra = pathlib.Path("/etc/valcon-privacy/torrc")  # for bridges, where a network blocks Tor
    if extra.exists():
        settings.append(f"%include {extra}")
    (folder / "torrc").write_text("\n".join(settings) + "\n")
    tor = subprocess.Popen(["/usr/bin/tor", "--defaults-torrc", "/dev/null", "-f", str(folder / "torrc")], stdin=subprocess.DEVNULL,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    os.set_blocking(tor.stdout.fileno(), False)
    waiting = selectors.DefaultSelector()
    waiting.register(tor.stdout, selectors.EVENT_READ)
    end, rest, problem = time.monotonic() + PATIENCE, "", ""
    try:
        while time.monotonic() < end:
            if stopped():
                raise Stopped
            if not waiting.select(0.3):
                continue
            data = tor.stdout.read()
            if data == b"":
                raise Failed("Tor stopped by itself." + (f" It said: {problem}" if problem else ""))
            *lines, rest = (rest + (data or b"").decode(errors="replace")).split("\n")
            for line in lines:
                if m := re.search(r"Bootstrapped (\d+)%.*?: (.*)", line):
                    report(int(m[1]), m[2])
                    if m[1] == "100":
                        return tor
                elif m := re.search(r"\[(?:warn|err)\] (.*)", line):
                    problem = m[1]
        raise Failed("Tor could not connect. The network may block it, or the VPN block may be on without a VPN."
                     + (f" Tor said: {problem}" if problem else ""))
    except BaseException:
        stop(tor)
        raise


def stop(process):
    process.terminate()
    try:
        process.wait(5)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()


def sandbox(folder, firefox):
    """The bubblewrap command. The browser sees the system read-only and an empty home folder."""
    runtime = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}"))
    inside = "/run/user/private"
    # A login at the computer comes with a capability (CAP_WAKE_ALARM) that bubblewrap refuses to start with.
    args = ["/usr/bin/setpriv", "--inh-caps=-all", "--ambient-caps=-all",
            "/usr/bin/env", "-i",   # bubblewrap stays visible inside as process 1, so it starts without the user's environment too
            "/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--hostname", "localhost",
            "--ro-bind", "/usr", "/usr", "--ro-bind", "/etc", "/etc", "--proc", "/proc", "--dev", "/dev",
            "--tmpfs", "/tmp", "--tmpfs", "/run", "--dir", inside, "--chmod", "0700", inside, "--tmpfs", str(HOME)]
    for name in ("bin", "lib", "lib64", "sbin"):
        args += ["--symlink", f"usr/{name}", f"/{name}"]
    for path in ("/dev/dri", "/sys/dev/char", "/sys/devices/pci0000:00"):  # graphics
        args += ["--dev-bind-try" if path == "/dev/dri" else "--ro-bind-try", path, path]
    screen = runtime / os.environ.get("WAYLAND_DISPLAY", "wayland-0")  # may be a full path, which then wins
    for source, target in ((screen, "wayland-0"), (runtime / "pulse/native", "pulse/native")):
        args += ["--ro-bind-try", str(source), f"{inside}/{target}"]
    args += ["--ro-bind", str(folder / "socks"), SOCKET, "--bind", str(folder / "profile"), str(HOME / "profile"),
             "--bind", str(SAVED), str(HOME / "Downloads"), "--chdir", str(HOME), "--clearenv",
             "--setenv", "HOME", str(HOME), "--setenv", "PATH", "/usr/bin:/bin", "--setenv", "LANG", os.environ.get("LANG", "C.UTF-8"),
             "--setenv", "XDG_RUNTIME_DIR", inside, "--setenv", "MOZ_ENABLE_WAYLAND", "1", "--setenv", "MOZ_CRASHREPORTER_DISABLE", "1",
             "--setenv", "WAYLAND_DISPLAY", "wayland-0"]
    return [*args, "--", "/usr/bin/firefox-esr", "--name", "valcon-private-browser", "--no-remote", "--profile", str(HOME / "profile"),
            *(firefox or ["--private-window", f"file://{START}"])]  # looks different from the ordinary browser


def write_preferences(profile):
    (profile / "user.js").write_text("".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in PREFERENCES.items()))


def browse(firefox, report, stopped=lambda: False, opened=lambda: None):
    """Run one private browsing session. Returns when the browser is closed."""
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    lock = open(STATE / "lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise Failed("The private browser is already open.")
    SAVED.mkdir(parents=True, exist_ok=True)
    if runtime := os.environ.get("XDG_RUNTIME_DIR"):
        for left in pathlib.Path(runtime).glob("valcon-tor-*"):  # by a browser that was killed
            shutil.rmtree(left, ignore_errors=True)
    # The profile stays in memory, and goes away with the session.
    folder = pathlib.Path(tempfile.mkdtemp(prefix="valcon-tor-", dir=os.environ.get("XDG_RUNTIME_DIR")))
    tor = None
    try:
        (folder / "profile").mkdir()
        write_preferences(folder / "profile")
        tor = start_tor(folder, report, stopped)
        opened()
        browser = subprocess.Popen(sandbox(folder, firefox), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL if not os.environ.get("VALCON_DEBUG") else None)
        while browser.poll() is None:
            tor.stdout.read()  # keep its log from filling the pipe
            time.sleep(0.5)
        if browser.returncode:
            raise Failed(f"The browser stopped with error {browser.returncode}.")
    finally:
        if tor:
            stop(tor)
        shutil.rmtree(folder, ignore_errors=True)


def main(args):
    if args and not re.match(r"https?://", args[0]) and args[0] != "--headless":
        print("The address must start with https:// or http://", file=sys.stderr)
        return 2
    if args and args[0] != "--headless":
        args = ["--private-window", args[0]]
    if "--headless" not in args and os.environ.get("WAYLAND_DISPLAY") and not sys.stdout.isatty():
        import window
        return window.browse(args)
    try:
        browse(args, lambda percent, text: print(f"Tor {percent}%: {text}", flush=True))
    except Failed as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    return 0
