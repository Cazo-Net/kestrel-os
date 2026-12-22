#!/usr/bin/env python3
"""Boot a desktop image that was built with RECON=1 and check Client mode in QEMU.

Attacks a workspace from the inside, on the image's own kernel and in a real KWin session, then
opens and closes one by its window. Results go to tests/results-client/.
"""
import argparse, base64, json, pathlib, sys, time

from desktop_test import HERE, KVM, TOP, VERSION, VM


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results-client")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    slow = 1 if KVM else 6
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    def send(source, target):
        data = base64.b64encode(source.read_bytes()).decode()
        vm.run(f"mkdir -p $(dirname {target}); : > /tmp/b64")
        for i in range(0, len(data), 3000):   # the serial line takes 4096 characters
            vm.run(f"echo {data[i:i + 3000]} >> /tmp/b64")
        vm.run(f"base64 -d /tmp/b64 > {target}")

    def desks():
        return vm.run("busctl --user get-property org.kde.KWin /VirtualDesktopManager org.kde.KWin.VirtualDesktopManager desktops")[1]

    vm = VM(a.iso, a.results, None)
    try:
        for _ in range(5 if KVM else 16):
            time.sleep(1)
            vm.key("up")   # any key stops the countdown, once the menu is there
        for k in ("home", "down", "down", "ret"):   # the serial console entry
            vm.key(k)
            time.sleep(0.5)
        vm.expect(r"valcon login:", 200 * slow)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"[Pp]assword:", 60 * slow)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"\$ ", 60 * slow)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        for _ in range(60 * slow):
            if vm.run("pgrep -x plasmashell && ! pgrep -x ksplashqml")[0] == 0:
                break
            time.sleep(5)
        time.sleep(10 * slow)
        vm.run("export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE KDE_FULL_SESSION=true KDE_SESSION_VERSION=6")

        send(TOP / "desktop/recon/tests/test_client.py", "/tmp/t/desktop/recon/tests/test_client.py")
        vm.run("((python3 /tmp/t/desktop/recon/tests/test_client.py; echo ended) >/tmp/attacks 2>&1 &)")
        for _ in range(90):
            vm.key("shift")  # the screen locks after five idle minutes
            if vm.run("tail -1 /tmp/attacks | grep -x ended")[0] == 0:
                break
            time.sleep(10)
        _, out = vm.run("tail -40 /tmp/attacks")
        check("The attacks from inside a workspace fail", "\nOK" in "\n" + out, " ".join(out.split())[-900:])

        vm.run("""python3 -c "import sys; sys.path.insert(0, '/usr/lib/valcon-ai'); from valcon_ai.cli import create; """
               """create('northwind', 'Northwind Ltd', 'Letter of 1 December', 'northwind.example', '')" """)
        vm.run("echo hello > ~/mine.txt")
        before = desks()
        vm.run("(kstart --application valcon-client >/dev/null 2>&1 &)")
        time.sleep(12 * slow)
        vm.screenshot("1-choose")
        vm.run("pkill -f bin/valcon-client; (valcon-client northwind >/tmp/client.log 2>&1 &)")
        status, out = vm.wait("pgrep -f valcon-inside", 60 * slow)
        time.sleep(4 * slow)
        check("A workspace opens", status == 0, out + vm.run("cat /tmp/client.log")[1])
        check("It has a desktop with the client's name", "Northwind Ltd" in desks() and "Northwind Ltd" not in before, desks())
        vm.screenshot("2-workspace")
        _, out = vm.run("pgrep -a 'konsole|firefox-esr|valcon-files'")
        check("No program runs that nobody asked for", not out.strip(), out)

        vm.key("spc")   # the Terminal button has the focus
        status, _ = vm.wait("pgrep -x konsole", 60 * slow)
        time.sleep(6 * slow)
        for c in "ls -a ~ > ~/seen":
            vm.key(*{" ": ("spc",), "-": ("minus",), "~": ("shift", "grave_accent"), ">": ("shift", "dot"), "/": ("slash",)}.get(c, (c,)))
            time.sleep(0.15 * slow)
        vm.key("ret")
        time.sleep(3 * slow)
        vm.screenshot("3-terminal")
        _, out = vm.run("cat ~/engagements/northwind/home/seen")
        check("Its terminal works and sees only the client's home", status == 0 and "client" in out and "mine.txt" not in out, out)

        vm.key("alt", "tab")   # back to the Client mode window
        time.sleep(3 * slow)
        for key in ("tab", "spc"):
            vm.key(key)
            time.sleep(slow)
        status, _ = vm.wait("pgrep -x firefox-esr", 60 * slow)
        time.sleep(12 * slow)
        vm.screenshot("4-browser")
        _, out = vm.run("cd; find . -name prefs.js -not -path './.cache/*'")
        check("The browser opens there, with a profile of its own", status == 0 and out.count("prefs.js") == 1
              and "engagements/northwind/home/" in out, out)

        klipper = "busctl --user call org.kde.klipper /klipper org.kde.klipper.klipper"
        vm.run(f"{klipper} setClipboardContents s northwind-password")
        _, copied = vm.run(f"{klipper} getClipboardHistoryMenu")
        pid = vm.run("pgrep -x valcon-client")[1].split()[-1]   # the window, which clears the clipboard last
        _, out = vm.run("for p in $(pgrep -f 'valcon-client|valcon-inside'); do grep -H -E '^(Name|RssAnon)' /proc/$p/status; done")
        print("memory:", " ".join(out.split()), flush=True)
        vm.key("alt", "tab")
        time.sleep(3 * slow)
        vm.key("alt", "f4")
        time.sleep(3 * slow)
        vm.screenshot("5-close")
        vm.key("shift", "tab")   # from Cancel to Close workspace
        time.sleep(slow)
        vm.key("spc")
        for _ in range(20):
            if vm.run(f"kill -0 {pid}")[0]:
                break
            time.sleep(slow)
        _, out = vm.run("pgrep -a 'konsole|firefox-esr|bwrap'; pgrep -af 'valcon-inside|screen.py'")
        check("Closing it ends everything in it", not out.strip(), out)
        check("Its desktop is gone", "Northwind Ltd" not in desks(), desks())
        _, out = vm.run(f"{klipper} getClipboardHistoryMenu; tail -1 ~/engagements/northwind/log.jsonl")
        check("The clipboard is empty and the record is complete", "northwind-password" in copied and "northwind-password" not in out
              and "workspace closed" in out, f"before: {copied}; after: {out}")
        _, out = vm.run("systemctl --failed --no-legend --plain; coredumpctl --no-legend 2>/dev/null")
        check("No failed services", not out.strip(), out)
        vm.serial.sendall(b"sudo poweroff\n")
        vm.proc.wait(180 * slow)
    except Exception as e:
        check("Test finished", False, repr(e))
        vm.screenshot("error")
    finally:
        vm.proc.kill()
        (a.results / "results.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(f"{sum(c['passed'] for c in checks)} of {len(checks)} checks passed")
    sys.exit(not all(c["passed"] for c in checks))


if __name__ == "__main__":
    main()
