#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU and check Valcon's own apps in it.

Runs each app's tests inside the system, starts the app the way the launcher does, uses it
with a keyboard and takes a screenshot. Results go to tests/results/apps/.
"""
import argparse, csv, http.server, io, json, pathlib, tarfile, threading, time

from desktop_test import KVM, TOP, VERSION, VM, HERE
from inspector_test import SESSION, serve

SLOW = 1 if KVM else 6
SHIFTED = {" ": ("spc",), ".": ("dot",), "-": ("minus",), "\n": ("ret",), "\t": ("tab",)}
OUTCOME = "grep -hE '^(Ran|OK|FAILED|FAIL:|ERROR:|[A-Za-z]+Error:)'"


def write(vm, text):
    """Type on the virtual keyboard."""
    for c in text:
        vm.key(*SHIFTED.get(c, ("shift", c.lower()) if c.isupper() else (c,)))
        time.sleep(0.05 * SLOW)


def wait_for_window(vm, name):
    """Wait until an app has a window, so that no key goes to another one. KWin lists the windows for the search."""
    rc, _ = vm.wait(f"busctl --user call org.kde.KWin /WindowsRunner org.kde.krunner1 Match s {name} | grep -q ') [1-9]'", 60 * SLOW)
    if rc:
        vm.screenshot(f"no-window-{name}")
        raise TimeoutError(f"{name} has no window")
    time.sleep(3 * SLOW)


def launch(vm, name):
    vm.run(f"(kstart --application {name} >/dev/null 2>&1 &)")
    wait_for_window(vm, name)


def vault(vm, check):
    rc, out = vm.run(f"python3 -B apps/tests/test_vault.py > vault.log 2>&1; {OUTCOME} vault.log", 200 * SLOW)
    check("Vault: the storage and encryption tests pass", "OK" in out.split() and "FAIL" not in out, out.replace("\n", " "))
    rc, out = vm.run(f"python3 -B apps/tests/test_vault_window.py > window.log 2>&1; {OUTCOME} window.log", 300 * SLOW)
    check("Vault: the window tests pass on the desktop", "OK" in out.split() and "FAIL" not in out, out.replace("\n", " "))
    launch(vm, "valcon-vault")
    write(vm, "Northwind\tcorrect horse battery\tcorrect horse battery\n")
    time.sleep(8 * SLOW)
    rc, out = vm.run("stat -c '%a %n' ~/Vaults ~/Vaults/Northwind ~/Vaults/Northwind/vault.json ~/Vaults/Northwind/index")
    check("Vault: a vault made with the keyboard is private", rc == 0 and [l.split()[0] for l in out.split("\n")] == ["700", "700", "600", "600"], out)
    vm.key("ctrl", "n")
    time.sleep(3 * SLOW)
    write(vm, "Admin login without rate limit\nThe client confirmed the test account on the phone.")
    time.sleep(4 * SLOW)
    vm.screenshot("vault-1-entry")
    rc, out = vm.run("p=$(pgrep -f /usr/bin/valcon-vault); cat /proc/$p/limits | grep core; head -c1 /proc/$p/mem 2>&1; ls -l /proc/$p/exe 2>&1")
    check("Vault: other programs of the user cannot look into it", "ermission denied" in out and " 0 " in out, " ".join(out.split()))
    rc, out = vm.run("grep -rl -e 'rate limit' -e 'Admin login' ~/Vaults ~/.local ~/.cache ~/.config 2>/dev/null")
    check("Vault: the text is nowhere on the disk in the clear", not out, out)
    vm.run("loginctl lock-session $(loginctl | awk '/seat0/{print $1; exit}')")
    time.sleep(6 * SLOW)
    vm.run("loginctl unlock-session $(loginctl | awk '/seat0/{print $1; exit}')")
    time.sleep(6 * SLOW)
    vm.screenshot("vault-2-locked-with-the-screen")
    vm.run("pkill -f /usr/bin/valcon-vault")


def store(vm, check):
    for name, what in (("store", "the list and safety checks"), ("store_window", "the window tests")):
        rc, out = vm.run(f"python3 -B apps/tests/test_{name}.py > {name}.log 2>&1; {OUTCOME} {name}.log", 120 * SLOW)
        check(f"Store: {what} pass", "OK" in out.split() and "FAIL" not in out, out.replace("\n", " "))
    rc, out = vm.run("python3 -c \"import sqlite3; print(sqlite3.connect('/usr/share/valcon-store/catalog.db').execute('select count(*) from app').fetchone()[0])\"; "
                     "ls /usr/share/valcon-store/icons | wc -l")
    check("Store: the image has Debian's apps and their icons", rc == 0 and all(int(n) > 1000 for n in out.split()), out.replace("\n", " "))
    launch(vm, "valcon-store")
    vm.screenshot("store-1-start")
    write(vm, "photoshop")
    time.sleep(3 * SLOW)
    vm.screenshot("store-2-instead")
    write(vm, "\n")
    time.sleep(6 * SLOW)
    vm.screenshot("store-3-app")
    rc, out = vm.run("pkaction --action-id com.cazonet.valcon.store.debian --verbose | grep implicit; /usr/lib/valcon-apps/valcon_store/debian.py remove plasma-desktop")
    check("Store: installing needs a password, and Valcon's own parts stay", out.count("auth_admin") == 3 and "part of Valcon" in out, " ".join(out.split()))
    vm.run("pkill -f /usr/bin/valcon-store")


def netscan(vm, check):
    rc, out = vm.run(f"python3 -B apps/tests/test_netscan.py > netscan.log 2>&1; {OUTCOME} netscan.log; grep took netscan.log", 300 * SLOW)
    check("Network Scanner: the tests pass on a made-up network", "OK" in out.split() and "FAIL" not in out, out.replace("\n", " "))
    # QEMU's own small network: a router at 10.0.2.2, which is this computer, and a name server at 10.0.2.3
    page = type("Page", (http.server.BaseHTTPRequestHandler,), {
        "log_message": lambda *a: None, "do_GET": lambda s: (s.send_response(200), s.end_headers(), s.wfile.write(b"<title>Test page</title>"))})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 8123), page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    launch(vm, "valcon-netscan")
    write(vm, "Test network\t\tQEMU user network\t \t\n")
    time.sleep(3 * SLOW)
    vm.key("f5")
    rc, out = vm.run("cd ~/engagements/test-network; for i in $(seq 60); do sleep 3; grep -q '\"result\": \"done\"' network.json && break; done; "
                     "python3 -c 'import json; d = json.load(open(\"network.json\"))[\"devices\"]; "
                     "print({v[\"address\"]: {p: q[\"text\"] for p, q in v[\"ports\"].items()} for v in d.values()})'; cd", 240 * SLOW)
    check("Network Scanner: finds the devices of the real network", all(a in out for a in ("10.0.2.2'", "10.0.2.3'", "10.0.2.15'")), out)
    check("Network Scanner: names the service on an open port", "'8123': 'Test page" in out)
    vm.key("tab")
    vm.key("down")
    time.sleep(2 * SLOW)
    vm.screenshot("netscan")
    server.shutdown()
    vm.run("pkill -f /usr/bin/valcon-netscan")


def monitor(vm, check):
    rc, out = vm.run(f"python3 -B apps/tests/test_monitor.py > monitor.log 2>&1; {OUTCOME} monitor.log; grep takes monitor.log", 200 * SLOW)
    check("Monitor: the tests pass on the desktop", "OK" in out.split() and "FAIL" not in out, out.replace("\n", " "))
    launch(vm, "org.kde.konsole")
    vm.key("meta_l", "esc")
    wait_for_window(vm, "valcon-monitor")
    rc, out = vm.run("pgrep -af valcon-monitor")
    check("Monitor: Meta+Esc opens it", "/usr/bin/valcon-monitor" in out, out)
    vm.screenshot("monitor-1-overview")
    vm.key("ctrl", "3")
    time.sleep(4 * SLOW)
    vm.key("ctrl", "f")
    write(vm, "konsole")
    vm.key("tab")
    vm.key("down")
    time.sleep(3 * SLOW)
    vm.screenshot("monitor-2-programs")
    vm.key("ctrl", "4")
    vm.key("esc")
    time.sleep(4 * SLOW)
    vm.screenshot("monitor-3-network")
    rc, out = vm.run("p=$(pgrep -f /usr/bin/valcon-monitor); a=$(cut -d' ' -f14,15 /proc/$p/stat); sleep 60; b=$(cut -d' ' -f14,15 /proc/$p/stat); "
                     "echo $a $b | awk '{print ($3 + $4 - $1 - $2) / 60}'; grep VmRSS /proc/$p/status", 120)
    print("Monitor, open on its last page: percent of one processor and memory:", " ".join(out.split()), flush=True)
    vm.run("pkill -f /usr/bin/valcon-monitor; pkill konsole")


def traffic(vm, check):
    rc, out = vm.run(f"python3 -B apps/tests/test_traffic.py > traffic.log 2>&1; {OUTCOME} traffic.log; grep -h ' takes\\? ' traffic.log", 200 * SLOW)
    check("Traffic: the tests pass on the desktop", "OK" in out.split() and "FAIL" not in out, out.replace("\n", " "))
    size = 20_000_000
    page = type("Page", (http.server.BaseHTTPRequestHandler,), {
        "log_message": lambda *a: None,
        "do_GET": lambda s: (s.send_response(200), s.send_header("Content-Length", size), s.end_headers(), s.wfile.write(bytes(size)))})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 8124), page)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    state = "systemctl is-active valcon-traffic"
    before = vm.run(state)[1]
    launch(vm, "valcon-monitor")
    vm.key("ctrl", "2")
    time.sleep(5 * SLOW)
    rc, out = vm.run(f"{state}; ps -o user=,args= -C valcon-traffic; sudo journalctl -u valcon-traffic -b -o cat --no-pager | tail -5")
    check("Traffic: the counter runs once the page is open, and not as root", before == "inactive" and out.startswith("active") and "root" not in out, out)
    vm.key("ctrl", "r")
    vm.run("curl -s -o /dev/null http://10.0.2.2:8124/; curl -s -m 5 --resolve shop.example.org:8124:10.0.2.2 https://shop.example.org:8124/")
    time.sleep(3 * SLOW)
    vm.screenshot("traffic-1-download")
    vm.key("ctrl", "r")
    rc, out = vm.run("sleep 2; stat -c %a ~/.local/share/valcon-monitor/traffic; cat ~/.local/share/valcon-monitor/traffic/*.csv")
    rows = [r for r in csv.reader(out.split("\n")[1:]) if r[1:2] == ["curl"]]
    got = sum(int(r[-2]) for r in rows)
    check("Traffic: a download by a program that has ended is counted right", rows and size < got < size * 1.06, f"{got:,} of {size:,} bytes. {out}")
    check("Traffic: the name in a TLS greeting is shown", any(r[4] == "shop.example.org" for r in rows))
    check("Traffic: recordings are private", out.startswith("700"))
    rc, out = vm.run("p=$(pgrep -f /usr/bin/valcon-monitor); q=$(pgrep -x valcon-traffic); use() { cut -d' ' -f14,15 /proc/$p/stat /proc/$q/stat; }; a=$(use); "
                     "curl -s --limit-rate 300k -m 60 -o /dev/null http://10.0.2.2:8124/; b=$(use); "
                     "echo $a $b | awk '{print ($5 + $6 - $1 - $2) / 60, ($7 + $8 - $3 - $4) / 60}'; grep -h VmRSS /proc/$p/status /proc/$q/status", 120)
    print("Traffic, open with one download: percent of one processor and memory, of the monitor and of the counter:", " ".join(out.split()), flush=True)
    vm.run("/usr/bin/valcon-monitor --memory")
    time.sleep(6 * SLOW)
    rc, out = vm.run("pgrep -c -f /usr/bin/valcon-monitor")
    check("Monitor: a second start shows a page in the open window", out == "1", out)
    vm.screenshot("monitor-4-memory")
    vm.run("pkill -f /usr/bin/valcon-monitor; sleep 3")
    check("Traffic: the counter ends with the monitor", vm.run(state)[1] == "inactive")
    server.shutdown()


def native_tests(vm, check, name, program):
    rc, out = vm.run(f"SLOW={SLOW} LD_LIBRARY_PATH=apps apps/{program} > {program}.log 2>&1; grep -aE '^(Totals|FAIL|QFATAL|QINFO)' {program}.log", 200 * SLOW)
    passed = "Totals" in out and " 0 failed" in out
    if not passed:
        out += "\n" + vm.run(f"tail -n 8 {program}.log")[1]
    check(f"{name}: the tests pass on the desktop", passed, out.replace("\n", " "))


def files(vm, check):
    native_tests(vm, check, "Files", "files-test")
    vm.run("mkdir -p ~/Pictures/Site; echo 'Meeting on Monday' > ~/Documents/notes.txt; for w in /usr/share/wallpapers/Valcon*; do cp $w/contents/images/*.png ~/Pictures/Site/${w##*/}.png; done; "
           "cp /bin/true ~/Documents/invoice.pdf")
    vm.key("meta_l", "e")
    wait_for_window(vm, "Valcon")
    rc, out = vm.run("pgrep -af valcon-files")
    check("Files: Meta+E opens it", "/usr/bin/valcon-files" in out, out)
    vm.screenshot("files-1-home")
    vm.run("pkill -x valcon-files; sleep 1")
    vm.run("for v in $(systemctl --user show-environment | grep ^KDE_); do export $v; done; (xdg-open ~/Pictures/Site >/dev/null 2>&1 &)")
    time.sleep(8 * SLOW)
    rc, out = vm.run("busctl --user status org.freedesktop.FileManager1 | grep -E '^(Comm|UserUnit)'")
    check("Files: other programs open folders with it", "valcon-files" in out, out)
    vm.screenshot("files-2-pictures")
    vm.run("pkill -x valcon-files; sleep 1")
    rc, out = vm.run("busctl --user call org.freedesktop.FileManager1 /org/freedesktop/FileManager1 org.freedesktop.FileManager1 ShowItems ass 1 "
                     "file:///home/valcon/Documents/invoice.pdf ''; systemctl --user is-active valcon-files", 60 * SLOW)
    check("Files: a program that wants to show a file starts it", rc == 0 and out.endswith("active") and "inactive" not in out, out)
    time.sleep(5 * SLOW)
    vm.screenshot("files-3-a-program-that-pretends")
    print("Files, memory with one window:", vm.run("grep -h Pss: /proc/$(pgrep -x valcon-files)/smaps_rollup")[1], flush=True)
    vm.run("pkill -x valcon-files")


def editor(vm, check):
    native_tests(vm, check, "Editor", "editor-test")
    vm.run("for v in $(systemctl --user show-environment | grep ^KDE_); do export $v; done; mkdir -p ~/recon; "
           "printf '# Targets\\n\\n- shop.example.com\\n' > ~/recon/targets.md; "
           "printf 'import socket\\n\\n\\ndef reach(host, port=443):\\n    \"\"\"Whether something answers there.\"\"\"\\n    with socket.create_connection((host, port), 5):\\n        return True\\n' > ~/recon/reach.py; "
           "(xdg-open ~/recon/reach.py >/dev/null 2>&1 &)")
    wait_for_window(vm, "reach.py")
    rc, out = vm.run("pgrep -af valcon-editor")
    check("Editor: other programs open texts with it", "/usr/bin/valcon-editor" in out, out)
    vm.screenshot("editor-1-code")
    print("Editor, memory with one window:", vm.run("grep -h Pss: /proc/$(pgrep -x valcon-editor)/smaps_rollup")[1], flush=True)
    vm.key("ctrl", "n")
    time.sleep(2 * SLOW)
    write(vm, "written down in a hurry")
    time.sleep(5 * SLOW)
    vm.run("pkill -SEGV -x valcon-editor; sleep 1")
    launch(vm, "valcon-editor")
    time.sleep(5 * SLOW)
    rc, out = vm.run("cd ~/.local/state/valcon/editor && stat -c %a . && ls *.run | wc -l && grep -h hurry *.txt; cd")
    check("Editor: after a crash the text is there again", out.split("\n") == ["700", "1", "written down in a hurry"], out)
    vm.screenshot("editor-2-after-a-crash")
    # As on an installed system: the live user has no password, and a rule that allows everything.
    vm.run("echo valcon:valcon | sudo chpasswd; sudo rm -f /usr/share/polkit-1/rules.d/sudo_on_live.rules; "
           "pkill -x valcon-editor; rm -f ~/.local/state/valcon/editor/*; (xdg-open /etc/hosts >/dev/null 2>&1 &)")
    wait_for_window(vm, "hosts")
    write(vm, "\n")
    vm.key("ctrl", "s")
    wait_for_window(vm, "Authentication")
    vm.screenshot("editor-3-a-file-of-the-system")
    write(vm, "valcon\n")
    rc, out = vm.wait("head -c1 /etc/hosts | grep -qx ''", 30 * SLOW)
    check("Editor: a file of the system is saved after the password", rc == 0, vm.run("stat -c '%a %U' /etc/hosts")[1])
    vm.run("pkill -x valcon-editor")


APPS = {"vault": vault, "netscan": netscan, "monitor": monitor, "traffic": traffic, "store": store, "files": files, "editor": editor}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("apps", nargs="*", default=list(APPS), help="which apps to test: " + ", ".join(APPS))
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results/apps")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as t:
        for f in sorted((TOP / "desktop/apps/tests").glob("*.py")):
            t.add(f, f"apps/tests/{f.name}")
        for f in [f"{app}-test" for app in ("files", "editor") if app in a.apps] + ["libQt6Test.so.6"]:   # from build.sh
            if (TOP / "output-desktop" / f).exists():
                t.add(TOP / "output-desktop" / f, f"apps/{f}")
    port = serve(packed.getvalue())

    vm = VM(a.iso, a.results, None)
    try:
        for _ in range(5 if KVM else 16):
            time.sleep(1)
            vm.key("up")   # any key stops the countdown, once the menu is there
        for k in ("home", "down", "down", "down", "ret"):
            vm.key(k)
            time.sleep(0.5)
        vm.expect(r"valcon login:", 200 * SLOW)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"\$ ", 60 * SLOW)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        end = time.time() + 300 * SLOW
        while time.time() < end and vm.run("pgrep -x plasmashell && ! pgrep -x ksplashqml")[0]:
            time.sleep(5)
        time.sleep(10 * SLOW)
        rc, out = vm.run(f"cd && curl -sf http://10.0.2.2:{port}/ | tar xz")
        check("Test files reach the system", rc == 0, out)
        vm.run(SESSION)
        # A sleeping computer answers no more, and the kernel's messages would end up in the answers.
        vm.run("sudo systemctl mask --runtime suspend.target; sudo dmesg --console-level alert")
        # The screen locks after five minutes without a key, and what this types later would go to the lock screen.
        vm.run("kwriteconfig6 --file kscreenlockerrc --group Daemon --key Autolock false; "
               "busctl --user call org.freedesktop.ScreenSaver /ScreenSaver org.kde.screensaver configure")
        for name in a.apps:
            APPS[name](vm, check)
        vm.serial.sendall(b"sudo systemctl poweroff\n")
        vm.proc.wait(90 * SLOW)
    finally:
        vm.proc.kill()
        (a.results / "results.json").write_text(json.dumps(checks, indent=2) + "\n")
    return 0 if checks and all(c["passed"] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
