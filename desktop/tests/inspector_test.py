#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU and check Valcon Inspector in it.

Runs the Inspector's own tests inside the system, then opens the file manager, uses the
right-click menu with a real pointer, and takes screenshots. Results go to
tests/results/inspector/. The samples are harmless and are made by inspector/tests/samples.py.
"""
import argparse, http.server, io, json, os, pathlib, subprocess, tarfile, threading, time

from PIL import Image

from desktop_test import DESKTOP_READY, KVM, TOP, VERSION, VM, HERE

SLOW = 1 if KVM else 6
SESSION = ("export XDG_RUNTIME_DIR=/run/user/$(id -u) WAYLAND_DISPLAY=wayland-0 XDG_CURRENT_DESKTOP=KDE "
           "XDG_MENU_PREFIX=plasma- DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/$(id -u)/bus; "
           "systemctl --user import-environment WAYLAND_DISPLAY")


def click(vm, x, y, button="left"):
    """Click at a position on the 1920x1080 display."""
    def send(*events):
        vm.qmp("input-send-event", events=list(events))
        time.sleep(0.3)
    send(*({"type": "abs", "data": {"axis": a, "value": v * 32767 // m}} for a, v, m in (("x", x, 1920), ("y", y, 1080))))
    for down in (True, False):
        send({"type": "btn", "data": {"button": button, "down": down}})


def find(picture, word):
    """The middle of a word on the screen, read from its picture (needs tesseract)."""
    data = io.BytesIO()
    image = Image.open(picture)
    image.resize((image.width * 2, image.height * 2)).save(data, "PNG", compress_level=1)
    tsv = subprocess.run(["tesseract", "-", "-", "--psm", "11", "tsv"], input=data.getvalue(),
                         capture_output=True, env={**os.environ, "OMP_THREAD_LIMIT": "1"}).stdout.decode()
    for row in tsv.splitlines()[1:]:
        f = row.split("\t")
        if len(f) == 12 and f[11].strip(".,\"' ").startswith(word):
            x, y, w, h = (int(v) // 2 for v in f[6:10])
            return x + w // 2, y + h // 2
    raise SystemExit(f"'{word}' is not in {picture}")


def serve(directory):
    """Offer the test files to the virtual machine, which reaches this port at 10.0.2.2."""
    quiet = type("Quiet", (http.server.BaseHTTPRequestHandler,), {
        "log_message": lambda *a: None,
        "do_GET": lambda s: (s.send_response(200), s.end_headers(), s.wfile.write(directory))})
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), quiet)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results/inspector")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    packed = io.BytesIO()
    with tarfile.open(fileobj=packed, mode="w:gz") as t:
        for f in ("test_inspector.py", "samples.py"):
            t.add(TOP / "desktop/inspector/tests" / f, f"inspector/tests/{f}")
    port = serve(packed.getvalue())

    vm = VM(a.iso, a.results, None)
    try:
        vm.serial_console()
        vm.expect(r"valcon login:", 200 * SLOW)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"\$ ", 60 * SLOW)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        end = time.time() + 300 * SLOW
        while time.time() < end and vm.run(DESKTOP_READY)[0]:
            time.sleep(5)

        # The tests use the installed copy, through the path they would use in the source.
        rc, out = vm.run(f"cd && curl -sf http://10.0.2.2:{port}/ | tar xz && mkdir -p inspector/includes && ln -s /usr inspector/includes/usr")
        check("Test files reach the system", rc == 0, out)
        rc, out = vm.run("valcon-inspect --self-test", 60 * SLOW)
        check("The isolation self-test passes as user valcon", rc == 0,
              f"{out.count('PASS')} passed, {out.count('FAIL')} failed")
        rc, out = vm.run("systemctl is-enabled clamav-freshclam.service clamav-freshclam-once.timer; pgrep -x freshclam; valcon-inspect --database")
        check("Nothing updates the malware database by itself, and none is in the image",
              out.count("masked") == 2 and "No malware database" in out, out)
        rc, out = vm.run("clamscan --version")
        check("ClamAV has the fixes of 1.4.7", rc == 0 and tuple(map(int, out.split()[1].split("/")[0].split("."))) >= (1, 4, 7), out)
        vm.run(SESSION)
        vm.run("mkdir -p ~/Suspicious && python3 -B -c \"import sys; sys.path.insert(0, 'inspector/tests'); import samples as s; "
               "open('Suspicious/Invoice.docm', 'wb').write(s.SUSPICIOUS['auto.docm'][0])\"")
        vm.run("sha256sum Suspicious/Invoice.docm > before")
        vm.run("(valcon-files --select ~/Suspicious/Invoice.docm >/dev/null 2>&1 &)")
        time.sleep(12 * SLOW)
        vm.screenshot("1-file-manager")
        x, y = find(a.results / "1-file-manager.png", "Invoice")
        click(vm, x, y - 40, "right")   # the icon above its name
        time.sleep(5 * SLOW)
        vm.screenshot("2-right-click-menu")
        click(vm, *find(a.results / "2-right-click-menu.png", "Inspect"))
        time.sleep(15 * SLOW)
        rc, out = vm.run("pgrep -af /usr/bin/valcon-inspector")
        check("The right-click entry opens the Inspector on the file", rc == 0 and "Invoice.docm" in out, out)
        vm.screenshot("3-report")
        rc, out = vm.run("sha256sum -c before")
        check("The inspected file is unchanged", rc == 0, out)
        # Side by side, because emulation without KVM is slow.
        rc, out = vm.run("for t in Findings HostileFiles KnownMalware TheFileIsLeftAlone CommandLine; do "
                         "python3 -B inspector/tests/test_inspector.py $t > $t.log 2>&1 & done; wait; grep -hE '^(Ran|OK|FAILED|FAIL:|ERROR:)' *.log", 400 * SLOW)
        check("The Inspector's tests pass in the system", out.split().count("OK") == 5 and "FAIL" not in out,
              " ".join(l for l in out.split("\n") if not l.startswith("[")))
        vm.serial.sendall(b"sudo systemctl poweroff\n")
        vm.proc.wait(90 * SLOW)
    finally:
        vm.proc.kill()
        (a.results / "results.json").write_text(json.dumps(checks, indent=2) + "\n")
    return 0 if checks and all(c["passed"] for c in checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
