#!/usr/bin/env python3
"""Boot Kestrel OS in QEMU and verify it over the serial console.

Writes the raw console log and the results to tests/results/.
Exits 0 only if every check passed.
"""
import json
import os
import re
import select
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RESULTS = ROOT / "tests" / "results"
VERSION = (ROOT / "VERSION").read_text().strip()
USER, PASSWORD = "kestrel", "kestrel"
BOOT_TIMEOUT = 240
CMD_TIMEOUT = 60


class Console:
    def __init__(self, log_path):
        self.log = open(log_path, "wb")
        self.proc = subprocess.Popen(
            [ROOT / "scripts" / "run-qemu.sh"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT)
        self.buf = ""

    def expect(self, pattern, timeout):
        """Return the text up to and including the match, and consume it."""
        deadline = time.monotonic() + timeout
        while True:
            m = re.search(pattern, self.buf)
            if m:
                text, self.buf = self.buf[:m.end()], self.buf[m.end():]
                return text
            left = deadline - time.monotonic()
            if left <= 0:
                raise TimeoutError(f"no {pattern!r} within {timeout} s")
            if select.select([self.proc.stdout], [], [], left)[0]:
                data = os.read(self.proc.stdout.fileno(), 65536)
                if not data:
                    raise EOFError(f"QEMU exited while waiting for {pattern!r}")
                self.log.write(data)
                self.log.flush()
                self.buf += data.decode(errors="replace").replace("\r", "")

    def send(self, line):
        self.proc.stdin.write(line.encode() + b"\n")
        self.proc.stdin.flush()

    def login(self):
        boot = self.expect(r"kestrel login: ", BOOT_TIMEOUT)
        self.send(USER)
        self.expect(r"Password: ", CMD_TIMEOUT)
        self.send(PASSWORD)
        self.expect(r"\$ ", CMD_TIMEOUT)
        # A wide terminal stops the shell from wrapping the commands it echoes.
        self.send("stty cols 1000")
        self.expect(r"\$ ", CMD_TIMEOUT)
        return boot

    def run(self, command):
        """Run a shell command. Return (exit status, output)."""
        # The marker is split so that the echoed command line can't match it.
        self.send(f"{command}; echo KESTREL'_'END=$?")
        self.expect(r"KESTREL'_'END=\$\?\n", CMD_TIMEOUT)
        out = self.expect(r"KESTREL_END=\d+\n", CMD_TIMEOUT)
        body, _, status = out.rpartition("KESTREL_END=")
        self.expect(r"\$ ", CMD_TIMEOUT)
        return int(status), body.strip()

    def sudo(self, command):
        self.send(f"sudo -k; sudo {command}")
        self.expect(r"[Pp]assword.*: ", CMD_TIMEOUT)
        self.send(PASSWORD)

    def close(self):
        if self.proc.poll() is None:
            self.proc.kill()
        self.proc.wait()
        self.log.close()


def main():
    RESULTS.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, ok, detail):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(f"{'PASS' if ok else 'FAIL'}  {name}: {detail}", flush=True)

    vm = Console(RESULTS / "boot.log")
    try:
        start = time.monotonic()
        boot = vm.login()
        seconds = time.monotonic() - start
        kernel = re.search(r"Linux version \S+", boot)
        check("kernel boot", kernel and "-kestrel" in kernel[0],
              f"{kernel and kernel[0]}, login after {seconds:.0f} s")
        check("no kernel panic or oops",
              not re.search(r"Kernel panic|Oops:|BUG:", boot), "boot log scanned")
        identity = [f"Kestrel OS {VERSION}", "Developed by CAZO NET",
                    "Architecture: x86_64"]
        check("identity shown at boot", all(s in boot for s in identity),
              " / ".join(identity))

        rc, out = vm.run("id")
        check("non-root login", rc == 0 and "uid=1000(kestrel)" in out, out)
        rc, out = vm.run("hostname")
        check("hostname", out == "kestrel", out)
        rc, out = vm.run("cat /etc/os-release")
        check("/etc/os-release", f'PRETTY_NAME="Kestrel OS {VERSION}"' in out,
              out.replace("\n", "; "))
        rc, out = vm.run("grep ' / ' /proc/mounts")
        check("root filesystem", " / ext4 rw" in out, out)
        rc, out = vm.run("busybox | head -n 1")
        check("BusyBox", "BusyBox v" in out, out)
        rc, out = vm.run(
            "python3 -c 'import json,platform,sys;"
            "print(platform.python_version(), json.dumps(sum(range(101))))'")
        check("Python 3", rc == 0 and re.fullmatch(r"3\.\S+ 5050", out), out)
        rc, out = vm.run("ip -4 -o addr show dev eth0")
        check("network address by DHCP", rc == 0 and "inet 10.0.2." in out, out)
        rc, out = vm.run("wget -T 5 -O /dev/null http://10.0.2.2:9/ 2>&1; "
                         "ip neigh show 10.0.2.2")
        check("gateway answers on the network", "lladdr" in out,
              out.splitlines()[-1] if out else "no output")
        rc, out = vm.run("cat /proc/meminfo | head -n 3")
        mem = {k: int(v) for k, v in re.findall(r"(\w+): +(\d+) kB", out)}
        used = (mem.get("MemTotal", 0) - mem.get("MemAvailable", 0)) // 1024
        check("memory use under 128 MiB", mem and used < 128,
              f"{used} MiB used of {mem.get('MemTotal', 0) // 1024} MiB")

        vm.sudo("reboot")
        again = vm.login()
        check("clean reboot", "reboot: Restarting system" in again
              and "Linux version" in again, "restarted and logged in again")
        vm.sudo("poweroff")
        vm.expect(r"reboot: Power down", CMD_TIMEOUT)
        code = vm.proc.wait(timeout=CMD_TIMEOUT)
        check("clean shutdown", code == 0, f"powered down, QEMU exit code {code}")
    except (TimeoutError, EOFError, subprocess.TimeoutExpired) as e:
        check("test run completed", False, str(e))
    finally:
        vm.close()

    passed = all(c["passed"] for c in checks)
    (RESULTS / "results.json").write_text(json.dumps(
        {"version": VERSION, "passed": passed,
         "finished": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
         "checks": checks}, indent=2) + "\n")
    print(f"\n{sum(c['passed'] for c in checks)} of {len(checks)} checks passed")
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
