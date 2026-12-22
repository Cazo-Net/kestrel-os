#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU and check Valcon's own apps in it.

Runs each app's tests inside the system, starts the app the way the launcher does, uses it
with a keyboard and takes a screenshot. Results go to tests/results/apps/.
"""
import argparse, io, json, pathlib, tarfile, time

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


def launch(vm, name):
    vm.run(f"(kstart --application {name} >/dev/null 2>&1 &)")
    time.sleep(8 * SLOW)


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
    time.sleep(3 * SLOW)
    vm.screenshot("store-3-app")
    rc, out = vm.run("pkaction --action-id com.cazonet.valcon.store.debian --verbose | grep implicit; /usr/lib/valcon-apps/valcon_store/debian.py remove plasma-desktop")
    check("Store: installing needs a password, and Valcon's own parts stay", out.count("auth_admin") == 3 and "part of Valcon" in out, " ".join(out.split()))
    vm.run("pkill -f /usr/bin/valcon-store")


APPS = {"vault": vault, "store": store}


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
