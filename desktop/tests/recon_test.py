#!/usr/bin/env python3
"""Boot a desktop image that was built with RECON=1 and check Valcon Recon in QEMU.

Runs Recon's own tests inside the image and opens its window on the desktop, with the result
that ../recon/tests/company_test.py saved in --company. Results go to tests/results-recon/.
"""
import argparse, base64, json, pathlib, sys, time

from desktop_test import HERE, KVM, TOP, VERSION, VM


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results-recon")
    p.add_argument("--company", type=pathlib.Path, default=TOP / "desktop/recon/tests/results")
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

    vm = VM(a.iso, a.results, None)
    try:
        for _ in range(5 if KVM else 16):
            time.sleep(1)
            vm.key("up")   # any key stops the countdown, once the menu is there
        for k in ("home", "down", "down", "down", "ret"):   # the serial console entry
            vm.key(k)
            time.sleep(0.5)
        vm.expect(r"valcon login:", 200 * slow)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"\$ ", 60 * slow)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        for _ in range(60 * slow):
            if vm.run("pgrep -x plasmashell && ! pgrep -x ksplashqml")[0] == 0:
                break
            time.sleep(5)
        time.sleep(10 * slow)

        send(TOP / "desktop/recon/tests/test_recon.py", "/tmp/t/desktop/recon/tests/test_recon.py")
        send(TOP / "cli/tests/fake_server.py", "/tmp/t/cli/tests/fake_server.py")
        _, out = vm.run("python3 /tmp/t/desktop/recon/tests/test_recon.py 2>&1 | grep -v -i warning | tail -25", 900)
        check("Recon's own tests pass in the image", "\nOK" in "\n" + out, " ".join(out.split())[-600:])
        for name in ("test_bounty.py", "fake_platforms.py"):
            send(TOP / "desktop/recon/tests" / name, f"/tmp/t/desktop/recon/tests/{name}")
        _, out = vm.run("python3 /tmp/t/desktop/recon/tests/test_bounty.py 2>&1 | grep -v -i warning | tail -25", 900)
        check("The bug bounty start's own tests pass in the image", "\nOK" in "\n" + out, " ".join(out.split())[-600:])
        for name in ("scope.toml", "recon.json"):
            send(a.company / name, f"$HOME/engagements/northwind/{name}")
        vm.run("export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE")
        vm.run("(kstart --application valcon-recon >/dev/null 2>&1 &)")
        time.sleep(12 * slow)
        _, out = vm.run("pgrep -af bin/valcon-recon")
        check("The window starts from its menu entry", "valcon-recon" in out, out)
        vm.screenshot("1-clients")
        vm.run("pkill -f bin/valcon-recon; (valcon-recon northwind >/tmp/recon.log 2>&1 &)")
        time.sleep(12 * slow)
        _, out = vm.run("pgrep -af bin/valcon-recon; tail -3 /tmp/recon.log")
        check("It opens a client", "northwind" in out, out)
        vm.screenshot("2-map")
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
