#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU and check Valcon's own apps in it.

Runs each app's tests inside the system, starts the app the way the launcher does, uses it
with a keyboard and takes a screenshot. Results go to tests/results/apps/.
"""
import argparse, http.server, io, json, pathlib, re, subprocess, tarfile, tempfile, threading, time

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


def usb_disk(vm, image):
    """Connect the image as a USB disk. Returns a function that unplugs it."""
    if not getattr(vm, "usb", None):
        vm.qmp("device_add", driver="qemu-xhci", id="usb")
        vm.usb = True
        time.sleep(3 * SLOW)
    vm.qmp("blockdev-add", **{"node-name": "disk", "driver": "raw", "file": {"driver": "file", "filename": str(image)}})
    vm.qmp("device_add", driver="usb-storage", id="stick", bus="usb.0", drive="disk", removable=True)
    time.sleep(3 * SLOW)

    def unplug():
        vm.qmp("device_del", id="stick")
        time.sleep(3 * SLOW)
        vm.qmp("blockdev-del", **{"node-name": "disk"})
    return unplug


def backup(vm, check):
    """Needs mkfs.exfat on this computer. The USB disk is a file in a temporary folder."""
    for part in ("TestBackup", "TestVaults TestSchedule TestPlaces", "TestWindow"):
        rc, out = vm.run(f"python3 -B -W ignore apps/tests/test_backup.py {part} > backup.log 2>&1; {OUTCOME} backup.log", 250 * SLOW)
        check(f"Backup: {part.replace('Test', '').lower()} tests pass", "OK" in out.split() and "FAIL" not in out, out.replace("\n", " "))
    folder = tempfile.TemporaryDirectory()
    image = pathlib.Path(folder.name) / "disk.img"
    with open(image, "wb") as f:
        f.truncate(2 << 30)
    subprocess.run(["mkfs.exfat", "-L", "BACKUP", str(image)], check=True, stdout=subprocess.DEVNULL)
    unplug = usb_disk(vm, image)
    archives = ("python3 -c \"import sys; sys.path.insert(0, '/usr/lib/valcon-apps'); from valcon_backup import borg, places, settings as s\n"
                "with places.ready(s.config()['target']) as a: print(len(borg.Repo(a, s.passphrase()).archives()))\"")

    def finished(since):
        for _ in range(60):
            rc, out = vm.run("cat ~/.local/state/valcon-backup/state.json; systemctl --user is-active valcon-backup.service")
            if not rc or "inactive" in out:
                last = re.search(r'"last": (\d+)', out)
                if last and int(last[1]) > since:
                    return True, " ".join(out.split())
            time.sleep(2 * SLOW)
        return False, " ".join(out.split())

    vm.run("mkdir -p ~/Documents && echo 'the northwind password is hunter2' > ~/Documents/report.txt")
    launch(vm, "valcon-backup")
    vm.screenshot("backup-1-place")
    vm.key("home")
    vm.key("ret")
    time.sleep(6 * SLOW)
    write(vm, "correct horse battery staple\tcorrect horse battery staple\t\t ")
    vm.screenshot("backup-2-passphrase")
    vm.key("shift", "tab")
    vm.key("shift", "tab")
    vm.key("ret")
    ok, out = finished(0)
    check("Backup: the first backup to a USB disk, set up with the keyboard", ok, out)
    time.sleep(3 * SLOW)
    vm.screenshot("backup-3-done")
    rc, out = vm.run("lsblk -nro MOUNTPOINTS /dev/disk/by-label/BACKUP; systemctl --user is-active valcon-backup.timer; pkill -f /usr/bin/valcon-backup; sleep 2; pgrep -fc /usr/bin/valcon-backup")
    check("Backup: the disk is free to unplug, and nothing keeps running", out.split() == ["active", "0"], " ".join(out.split()))

    vm.run("echo 'added later' > ~/Documents/later.txt; sed -i 's/\"last\": [0-9.]*/\"last\": 5/' ~/.local/state/valcon-backup/state.json")
    unplug()
    vm.run("systemctl --user start valcon-backup.service")
    time.sleep(3 * SLOW)
    vm.screenshot("backup-4-due-without-disk")
    unplug = usb_disk(vm, image)
    ok, out = finished(5)
    rc, count = vm.run(archives)
    check("Backup: a backup that is due starts by itself when the disk is connected", ok and count == "2", f"{count} backups; {out}")

    vm.run("rm -r ~/Documents ~/Vaults/Northwind")
    launch(vm, "valcon-backup")
    vm.key("tab")
    vm.key("spc")
    time.sleep(12 * SLOW)
    vm.screenshot("backup-5-restore")
    vm.key("ctrl", "f")
    write(vm, "later")
    time.sleep(3 * SLOW)
    for k in ("tab", "home", "spc", "tab", "tab", "spc"):
        vm.key(k)
        time.sleep(SLOW)
    time.sleep(10 * SLOW)
    vm.screenshot("backup-6-restored")
    rc, out = vm.run("cat ~/Restored*/Documents/later.txt")
    check("Backup: a deleted file comes back, chosen in the window", out == "added later", out)
    rc, out = vm.run(
        "python3 -c \"import sys; sys.path.insert(0, '/usr/lib/valcon-apps'); from valcon_backup import borg, places, restore, settings as s\n"
        "with places.ready(s.config()['target']) as a: r = borg.Repo(a, s.passphrase()); restore.restore(r, r.archives()[0], [], False)\n"
        "from valcon_vault.store import Vault; v = Vault.open(s.HOME / 'Vaults/Northwind', 'correct horse battery'); print(len(v.entries()), v.check())\"; cat ~/Documents/report.txt")
    check("Backup: everything comes back, and the restored vault opens undamaged", out == "1 []\nthe northwind password is hunter2", out)
    vm.run("pkill -f /usr/bin/valcon-backup; sync")
    unplug()
    found = subprocess.run(["grep", "-c", "-a", "-i", "-e", "hunter2", "-e", "northwind", "-e", "later.txt", str(image)], capture_output=True, text=True).stdout.strip()
    check("Backup: nothing on the USB disk is readable", found == "0", f"{found} matches in the disk's image")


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
    vm.key("ctrl", "2")
    time.sleep(4 * SLOW)
    vm.key("ctrl", "f")
    write(vm, "konsole")
    vm.key("tab")
    vm.key("down")
    time.sleep(3 * SLOW)
    vm.screenshot("monitor-2-programs")
    vm.key("ctrl", "3")
    vm.key("esc")
    time.sleep(4 * SLOW)
    vm.screenshot("monitor-3-network")
    rc, out = vm.run("p=$(pgrep -f /usr/bin/valcon-monitor); a=$(cut -d' ' -f14,15 /proc/$p/stat); sleep 60; b=$(cut -d' ' -f14,15 /proc/$p/stat); "
                     "echo $a $b | awk '{print ($3 + $4 - $1 - $2) / 60}'; grep VmRSS /proc/$p/status", 120)
    print("Monitor, open on its last page: percent of one processor and memory:", " ".join(out.split()), flush=True)
    vm.run("pkill -f /usr/bin/valcon-monitor; pkill konsole")


APPS = {"vault": vault, "backup": backup, "netscan": netscan, "monitor": monitor}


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
    port = serve(packed.getvalue())

    vm = VM(a.iso, a.results, None)
    try:
        for _ in range(5 if KVM else 16):
            time.sleep(1)
            vm.key("up")   # any key stops the countdown, once the menu is there
        for k in ("home", "down", "down", "ret"):
            vm.key(k)
            time.sleep(0.5)
        vm.expect(r"valcon login:", 200 * SLOW)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"[Pp]assword:", 60 * SLOW)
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
