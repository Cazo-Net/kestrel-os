#!/usr/bin/env python3
"""Boot a desktop image that was built with TOOLS=1 and check its tools in QEMU.

Runs "valcon-tools test" as the desktop user, then starts BloodHound and logs in to it.
Every target is inside the virtual machine. Results go to tests/results-tools/.
"""
import argparse, json, pathlib, sys, time

from desktop_test import HERE, KVM, TOP, VERSION, VM


def main():
    isos = sorted((TOP / "output-desktop").glob(f"*-desktop-{VERSION}-amd64.iso"))
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=isos[-1] if isos else None)
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results-tools")
    p.add_argument("--user", default="valcon")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    slow = 1 if KVM else 6
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    vm = VM(a.iso, a.results, None)
    try:
        for _ in range(5 if KVM else 16):
            time.sleep(1)
            vm.key("up")   # any key stops the countdown, once the menu is there
        for k in ("home", "down", "down", "ret"):   # the serial console entry
            vm.key(k)
            time.sleep(0.5)
        vm.expect(a.user + r" login:|" + a.user + "@", 200 * slow)
        vm.serial.sendall(a.user.encode() + b"\n")
        vm.expect(r"[Pp]assword:", 60 * slow)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"\$ ", 60 * slow)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)

        _, out = vm.run("systemctl is-active postgresql bloodhound; ss -Hltn | grep -vE '127\\.|\\[::1\\]'")
        check("BloodHound and its database are off until needed", "\nactive" not in "\n" + out, out.replace("\n", "; "))
        rc, out = vm.run("valcon-tools")
        check("The tools are listed", rc == 0 and "nuclei" in out)
        rc, out = vm.run("valcon-tools test", 5000)
        lines = [l for l in out.splitlines() if l.startswith(("PASS", "FAIL"))]
        for l in lines:
            check("Tool " + l.split()[1], l.startswith("PASS"), l)
        if rc:
            print(out)
        check("Every tool was tested", len(lines) >= 17, f"{len(lines)} tools")

        rc, out = vm.run("DISPLAY= WAYLAND_DISPLAY= bloodhound", 600)
        check("BloodHound starts", rc == 0, out.splitlines()[-1] if out else "")
        login = ("P=$(sudo sed -n 's/^bhe_default_admin_password=//p' /var/lib/bloodhound/first-login); "
                 "curl -s -H 'Content-Type: application/json' http://127.0.0.1:8080/api/v2/login "
                 "-d \"{\\\"login_method\\\":\\\"secret\\\",\\\"username\\\":\\\"admin\\\",\\\"secret\\\":\\\"$P\\\"}\" | cut -c1-60")
        _, out = vm.run(login, 1200)
        check("The first BloodHound login works", "user_id" in out)
        _, out = vm.run("ss -Hltn | grep -E ':(8080|5432|2112) '")
        check("BloodHound listens on this machine only", ":8080 " in out and all("127.0.0.1:" in l or "[::1]:" in l for l in out.splitlines()), out.replace("\n", "; "))
        rc, _ = vm.run("bloodhound stop && ! systemctl is-active postgresql", 300)
        check("BloodHound stops", rc == 0)
        vm.serial.sendall(b"sudo poweroff\n")
        vm.proc.wait(180 * slow)
    except Exception as e:
        check("Test finished", False, repr(e))
    finally:
        vm.proc.kill()
        (a.results / "results.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(f"{sum(c['passed'] for c in checks)} of {len(checks)} checks passed")
    sys.exit(not all(c["passed"] for c in checks))


if __name__ == "__main__":
    main()
