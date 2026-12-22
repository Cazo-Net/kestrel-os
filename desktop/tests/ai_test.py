#!/usr/bin/env python3
"""Boot a desktop image that was built with AI=1 and check the assistant in QEMU.

Runs the assistant's own tests inside the image, opens its window and asks the real
model one question there. Without KVM the model needs many minutes for that answer.
Results go to tests/results-ai/.
"""
import argparse, base64, json, pathlib, sys, time

from desktop_test import HERE, KVM, TOP, VERSION, VM

TESTS = TOP / "desktop/ai/tests"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results-ai")
    p.add_argument("--memory", default="8G")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    slow = 1 if KVM else 6
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    vm = VM(a.iso, a.results, None, memory=a.memory)
    try:
        time.sleep(5 if KVM else 12)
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

        rc, out = vm.run("valcon-ai model")
        check("The model is installed", rc == 0 and "Qwen3 4B" in out, out.replace("\n", "; "))
        rc, out = vm.run("cd /usr/share/valcon-ai/models && sha256sum *.gguf", 900)
        toml = (TOP / "desktop/ai/includes/usr/share/valcon-ai/models.toml").read_text()
        check("The model file is intact", rc == 0 and out.split()[0] in toml, out)
        for test in ("test_assistant.py", "test_window.py"):
            data = base64.b64encode((TESTS / test).read_bytes()).decode()
            vm.run(f": > /tmp/{test}.b64")
            for i in range(0, len(data), 3000):   # the serial line takes 4096 characters
                vm.run(f"echo {data[i:i + 3000]} >> /tmp/{test}.b64")
            rc, out = vm.run(f"base64 -d /tmp/{test}.b64 > /tmp/{test}; python3 /tmp/{test} 2>&1 | tail -3", 600)
            check(f"{test} passes in the image", "\nOK" in "\n" + out, " ".join(out.split()))
        vm.run("export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE")
        vm.run("(kstart --application valcon-ai >/dev/null 2>&1 &)")
        time.sleep(10 * slow)
        rc, out = vm.run("pgrep -af 'valcon-ai window'; pgrep -a llama-server")
        check("The window starts from its menu entry", "window" in out and "llama-server" in out)
        rc, out = vm.run("P=$(pgrep -x llama-server) && sudo cat /proc/$P/net/dev | tail -n +3 | grep -v ' lo:'; sudo ls -l /proc/$P/ns/net /proc/self/ns/net")
        spaces = [l.split("net:")[-1] for l in out.splitlines() if "net:[" in l]
        check("The model server has no network", len(set(spaces)) == 2, " ".join(spaces))
        vm.screenshot("1-window")
        for k in "any failed services":
            vm.key("spc" if k == " " else k)
            time.sleep(0.2)
        vm.key("ret")
        started = time.time()
        time.sleep(5 * slow)
        vm.screenshot("2-question")
        # The server uses the processor until the answer is complete.
        quiet = 0
        while time.time() - started < (300 if KVM else 7200) and quiet < 4:
            _, out = vm.run("top -b -d 3 -n 2 -p $(pgrep -x llama-server) | awk '/llama-server/{print $9}' | tail -1")
            quiet = quiet + 1 if out and float(out.split()[-1]) < 10 else 0
            time.sleep(5)
        vm.screenshot("3-answer")
        check("The model finishes an answer in the window", quiet >= 4, f"about {time.time() - started:.0f} s, look at 3-answer.png")
        rc, out = vm.run("P=$(pgrep -x llama-server); awk '/VmHWM/{print $2/1024 \" MiB\"}' /proc/$P/status; free -m | awk '/Mem:/{print $3\" MiB used of \"$2}'")
        check("Memory in use with the assistant open", rc == 0, out.replace("\n", "; "))
        rc, out = vm.run("systemctl --failed --no-legend --plain; coredumpctl --no-legend 2>/dev/null")
        check("No failed services", not out.strip(), out)
        vm.run("pkill -f 'valcon-ai window'")
        time.sleep(3 * slow)
        rc, _ = vm.run("pgrep -x llama-server")
        check("The model stops with the window", rc != 0)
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
