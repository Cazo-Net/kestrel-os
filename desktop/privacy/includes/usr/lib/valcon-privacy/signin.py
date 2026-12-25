"""Networks that want a sign-in first, as in hotels, trains and cafés.

Such a network answers the first web page that anyone asks for with a page of its own. Strict
settings get in its way: a VPN, the block, private name lookups, and a browser that insists on
encryption. So its page opens in a browser of its own, which has none of these, sees none of the
user's files and passwords, and forgets everything afterwards.
"""
import html
import http.client
import json
import os
import pathlib
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import browse  # noqa: E402

# The computer gets its updates from this server anyway. A page of the network's own looks different.
SERVER, PAGE, SIGN = "deb.debian.org", "/debian/dists/stable/Release", b"Origin: Debian"
RUNTIME = pathlib.Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
OFF = pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "valcon-privacy/no-signin-check"
SEEN = RUNTIME / "valcon-signin"
TOOL, BLOCK = "/usr/bin/valcon-privacy", "/usr/libexec/valcon-privacy-block"
TUNNEL = pathlib.Path("/sys/class/net/valcon-vpn")
BLOCKED = pathlib.Path("/etc/valcon-privacy/block.json")

PAUSE = 600   # seconds, as in valcon-privacy-block

PREFERENCES = {k: v for k, v in browse.PREFERENCES.items() if not k.startswith(("network.proxy.", "privacy.resistFingerprinting"))} | {
    "dom.security.https_only_mode": False,
    "dom.security.https_first": False,
    "dom.disable_open_during_load": False,   # some of these pages open a second window
    "network.dns.blockDotOnion": True,
    "browser.startup.homepage": f"http://{SERVER}/",
}


def nmcli(*args):
    return subprocess.run(["nmcli", "-e", "no", *args], text=True, capture_output=True, stdin=subprocess.DEVNULL).stdout


def network():
    """{"name", "uuid", "dns", "joined"} of the network that this computer is in, or None. "joined" is new each time."""
    for kind in ("wifi", "ethernet", "bt", "gsm"):   # the last two are a phone over Bluetooth and a modem
        for line in nmcli("-t", "-f", "TYPE,STATE,DEVICE", "device").splitlines():
            found, state, device = line.split(":", 2)
            if (found, state) != (kind, "connected"):
                continue
            shown = nmcli("-g", "GENERAL.CONNECTION,GENERAL.CON-UUID,GENERAL.CON-PATH,IP4.DNS,IP6.DNS", "device", "show", device).splitlines()
            servers = [s for part in shown[3:] for s in part.split(" | ") if s]
            if servers:
                return {"name": shown[0], "uuid": shown[1], "joined": shown[2], "dns": servers}
    return None


def probe():
    """What a web server says: "yes", "portal" when the network answers in its place, or "" for nothing."""
    try:
        line = http.client.HTTPConnection(SERVER, timeout=6)
        line.request("GET", PAGE, headers={"Range": "bytes=0-199"})
        said = line.getresponse()
        text = said.read(200)
    except (OSError, http.client.HTTPException):
        return ""
    if said.status in (200, 206):
        return "yes" if SIGN in text else "portal"
    if said.status in (301, 302, 303, 307, 308):
        return "" if "debian.org" in (said.getheader("Location") or "").split("?")[0] else "portal"
    return "portal" if said.status == 511 else ""


def sandbox(here, folder, command, screen=False):
    """The bubblewrap command. Names are looked up at the network's own server, and only in here."""
    (folder / "resolv.conf").write_text("".join(f"nameserver {s}\n" for s in here["dns"][:3]))
    (folder / "socks").touch()
    for name in ("profile", "downloads"):
        (folder / name).mkdir(exist_ok=True)
    args = [str(folder / "downloads") if a == str(browse.SAVED) else a for a in browse.sandbox(folder, [])]
    args = args[:args.index("--clearenv")] + (args[args.index("--clearenv"):args.index("--")] if screen else ["--clearenv", "--setenv", "PATH", "/usr/bin:/bin"])
    args.insert(args.index("--unshare-all") + 1, "--share-net")
    return [*args, "--ro-bind", str(folder / "resolv.conf"), os.path.realpath("/etc/resolv.conf"), "--", *command]


def check(here, folder):
    try:
        return subprocess.run(sandbox(here, folder, ["/usr/bin/python3", "-I", __file__, "probe"]), text=True, capture_output=True,
                              stdin=subprocess.DEVNULL, timeout=30).stdout.strip()
    except subprocess.TimeoutExpired:
        return ""


class Folder:
    """A folder in memory that goes away afterwards."""

    def __enter__(self):
        self.path = pathlib.Path(tempfile.mkdtemp(prefix="valcon-signin-", dir=RUNTIME))
        return self.path

    def __exit__(self, *_):
        shutil.rmtree(self.path, ignore_errors=True)


def proxy(key, usual=""):
    return subprocess.run(["kreadconfig6", "--file", "kioslaverc", "--group", "Proxy Settings", "--key", key, "--default", usual],
                          text=True, capture_output=True).stdout.strip()


def silent_proxy():
    """The proxy that was set for every program, when nothing answers there, or "". It stays on in the next network."""
    if proxy("ProxyType", "0") != "1":
        return ""
    host, _, port = proxy("httpProxy").removeprefix("http://").replace(" ", ":").rstrip("/").rpartition(":")
    if not host or not port:    # "use a proxy" without one
        return ""
    for _ in range(2):
        try:
            socket.create_connection((host.strip("[]"), int(port)), 5).close()
            return ""
        except (OSError, ValueError):
            time.sleep(2)
    return f"{host}:{port}"


def plain(name):
    """A network's name for a notification. A stranger chose it, and notifications show <a> and <b> as links and bold text."""
    return html.escape("".join(c if c.isprintable() else " " for c in name))


def look():
    """After joining a network: say so when it wants a sign-in, or has no internet. The user's service starts this whenever a network changes."""
    if TUNNEL.exists() or BLOCKED.exists():
        return   # nothing may go outside, and a VPN that works shows that nobody has to sign in
    time.sleep(2)   # joining takes a few steps, and each of them starts this
    here = network()
    if not here:
        SEEN.unlink(missing_ok=True)
        return
    now = json.dumps(here)
    if SEEN.exists() and SEEN.read_text() == now:
        return
    with Folder() as folder:
        for _ in range(3):
            if TUNNEL.exists() or BLOCKED.exists():
                return
            if said := check(here, folder):
                break
            time.sleep(3)
    SEEN.write_text(now)
    silent = said != "portal" and silent_proxy()
    # A company that wants a proxy lets nothing else out, so no answer means nothing there.
    if not silent and (said == "yes" or not said and proxy("ProxyType", "0") != "0"):
        return
    if silent:
        expire, act, words = "30000", "Open Settings", ("Your proxy does not answer in this network", f"Your programs and the updates go through {plain(silent)}. "
                                                        "Until you are back in the network that has it, turn it off under Proxy in the advanced settings.")
    elif said:
        expire, act, words = "0", "Sign in", ("This network wants you to sign in", f"{plain(here['name'])} lets you onto the internet after that.")
    else:
        expire, act, words = "-1", "Find the cause", ("Connected, but no internet", f"{plain(here['name'])} works, but the internet behind it does not answer.")
    ask = subprocess.Popen(["notify-send", "--app-name=Internet", "--icon=network-wireless", f"--expire-time={expire}", "--wait", f"--action=open={act}", "--",
                            *words], stdout=subprocess.PIPE, text=True)
    while ask.poll() is None:
        time.sleep(2)
        if (network() or {}).get("joined") != here["joined"]:
            ask.terminate()   # takes the message away as well
            SEEN.unlink(missing_ok=True)
            return
    if ask.stdout.read().strip() == "open":
        subprocess.Popen(["systemd-run", "--user", "--quiet", "--collect", *((TOOL, "signin") if said == "portal" else ("valcon-settings", "network"))])


def in_the_way():
    """What has to rest during the sign-in, in words, or ""."""
    vpn, block = TUNNEL.exists(), BLOCKED.exists()
    return "VPN and the block" if vpn and block else "VPN" if vpn else "block" if block else ""


def root(action):
    p = subprocess.run(["/usr/bin/pkexec", BLOCK, action], text=True, capture_output=True)
    if p.returncode:
        raise browse.Failed("Nothing was changed, because permission was not given." if p.returncode in (126, 127) else p.stderr.strip())


def open_page(command=None):
    """Open the network's page. Returns "yes" when the computer is online afterwards."""
    here = network()
    if not here:
        raise browse.Failed("No network is connected. Join the Wi-Fi network first.")
    vpn = None
    if TUNNEL.exists():
        active = json.loads(subprocess.run([TOOL, "list", "--json"], text=True, capture_output=True).stdout or "[]")
        vpn = next((each["uuid"] for each in active if each["active"]), None)
    paused = BLOCKED.exists()
    said, end = "", time.monotonic() + PAUSE - 10

    def ended(*_):
        raise KeyboardInterrupt
    for number in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(number, ended)
    with Folder() as folder:
        browser = None
        try:
            if paused:
                try:
                    root("pause")   # comes back by itself after a while, whatever happens to this program
                except browse.Failed:
                    paused = vpn = None   # nothing was taken away, so nothing has to come back
                    raise
            if vpn:
                subprocess.run(["nmcli", "--wait", "20", "connection", "down", vpn], capture_output=True)
            (folder / "profile").mkdir()
            (folder / "profile/user.js").write_text("".join(f"user_pref({json.dumps(k)}, {json.dumps(v)});\n" for k, v in PREFERENCES.items()))
            browser = subprocess.Popen(
                sandbox(here, folder, command or ["/usr/bin/firefox-esr", "--name", "valcon-signin", "--no-remote", "--profile",
                                                  str(browse.HOME / "profile"), f"http://{SERVER}/"], screen=True),
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=None if os.environ.get("VALCON_DEBUG") else subprocess.DEVNULL)
            while browser.poll() is None:
                time.sleep(2)
                if (vpn or paused) and time.monotonic() > end:
                    break   # a window that was forgotten must not keep them off
                if said != "yes" and (said := check(here, folder)) == "yes" and (vpn or paused):
                    time.sleep(3)   # to read the last page
                    break   # nothing stays open longer than it has to
            said = said if said == "yes" else check(here, folder)
        finally:
            if browser and browser.poll() is None:
                browse.stop(browser)
            missing = []
            if paused:
                try:
                    root("resume")
                except browse.Failed:
                    missing.append("The block did not come back yet. It does so by itself, ten minutes after it was paused.")
            if vpn:
                back = subprocess.run([TOOL, "on", vpn], text=True, capture_output=True)
                if back.returncode:
                    missing.append(f"The VPN did not come back: {' '.join(back.stderr.split())}")
            if missing:
                raise browse.Failed(" ".join([*(["You are signed in."] if said == "yes" else []), *missing]))
    return said


def main(args):
    if args == ["--check"]:
        here = network()
        with Folder() as folder:
            print(check(here, folder) if here and not in_the_way() else "")
        return 0
    if args == ["--look"]:
        look()
        return 0
    if args not in ([], ["--go"]):
        print("usage: valcon-privacy signin [--check]", file=sys.stderr)
        return 2
    if not args and os.environ.get("WAYLAND_DISPLAY") and not sys.stdout.isatty():
        import window
        return window.sign_in()
    if not args and (what := in_the_way()) and input(f"Your {what} will be off until you are signed in. Go on? [y/N] ").lower() not in ("y", "yes"):
        return 1
    try:
        said = open_page()
    except browse.Failed as e:
        print(e, file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    print("You are online." if said == "yes" else "There is no internet yet.")
    return 0 if said == "yes" else 1


if __name__ == "__main__" and sys.argv[1:] == ["probe"]:
    print(probe())
