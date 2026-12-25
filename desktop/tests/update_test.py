#!/usr/bin/env python3
"""Bring an update to a Valcon that is already installed, the way its owner does.

    update_test.py DISK PACKAGES [--before EARLIER]
                                       DISK: Valcon.vmdk of a ready-made machine from before the update
                                       PACKAGES: a folder with the .deb files of the update
                                       and of the Debian packages that it needs (update-files.sh --needs)
                                       EARLIER: the same for the update before, which is installed first

A server on this computer offers the packages, signed with a key made for the test. The machine finds them,
installs them from Valcon Settings, restarts, and goes back to before the update. The disk itself is
not changed. Needs apt-utils, gpg, qemu-utils and what vm_test.py needs. Results go to tests/results/update/.
"""
import argparse, base64, functools, http.server, json, os, pathlib, shutil, struct, subprocess, threading, time

import vm_test
from install_test import SLOW, wait_desktop

USER, PASSWORD = vm_test.USER, vm_test.PASSWORD
KEYRING, SOURCE = "/usr/share/keyrings/valcon-archive-keyring.pgp", "/etc/apt/sources.list.d/valcon.sources"
PORT = 8791
# The start of a 64-bit program with a window. It is only looked at, not run.
PROGRAM = (b"MZ" + bytes(58) + struct.pack("<I", 64) + b"PE\0\0" + struct.pack("<HH12xHHH", 0x8664, 0, 240, 2, 0x20b) + bytes(66)
           + struct.pack("<H", 2) + bytes(170))

# The start of an AppImage, also only looked at.
APPIMAGE = b"\x7fELF\2\1\1\0AI\2" + bytes(5) + struct.pack("<2HI3QI6H", 2, 62, 1, 0x400078, 64, 0, 0, 64, 56, 1, 0, 0, 0) + bytes(600)


def repository(packages, folder):
    """A signed update server in a folder, and its public key."""
    home = folder / "gnupg"
    new = not home.exists()
    home.mkdir(mode=0o700, exist_ok=True)
    env = {**os.environ, "GNUPGHOME": str(home)}
    run = functools.partial(subprocess.run, check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if new:
        run(["gpg", "--batch", "--passphrase", "", "--quick-gen-key", "Valcon update test", "ed25519", "sign", "1d"])
        run(["gpg", "--output", folder / "key.pgp", "--export"])
    apt = folder / "apt"
    shutil.rmtree(apt, ignore_errors=True)
    index = apt / "dists/trixie/main/binary-amd64"
    index.mkdir(parents=True)
    (apt / "pool").mkdir()
    for package in packages.glob("*.deb"):
        shutil.copy(package, apt / "pool")
    text = subprocess.run(["apt-ftparchive", "packages", "pool"], cwd=apt, check=True, capture_output=True, text=True).stdout
    (index / "Packages").write_text(text)
    release = subprocess.run(["apt-ftparchive", *(f"-oAPT::FTPArchive::Release::{k}={v}" for k, v in (
        ("Origin", "Valcon"), ("Suite", "trixie"), ("Codename", "trixie"), ("Components", "main"), ("Architectures", "amd64"))),
        "release", "dists/trixie"], cwd=apt, check=True, capture_output=True, text=True).stdout
    (apt / "dists/trixie/Release").write_text(release)
    run(["gpg", "--batch", "--clearsign", "-o", apt / "dists/trixie/InRelease", apt / "dists/trixie/Release"])
    names = [l.split(": ")[1] for l in text.splitlines() if l.startswith("Package: ")]
    return dict(zip(names, (l.split(": ")[1] for l in text.splitlines() if l.startswith("Version: "))))


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("disk", type=pathlib.Path)
    p.add_argument("packages", type=pathlib.Path)
    p.add_argument("--before", type=pathlib.Path, metavar="EARLIER")
    p.add_argument("--work", type=pathlib.Path, default=pathlib.Path("/tmp/valcon-update-test"))
    a = p.parse_args()
    shutil.rmtree(a.work, ignore_errors=True)
    a.work.mkdir(parents=True)
    results = vm_test.TOP / "desktop/tests/results/update"
    shutil.rmtree(results, ignore_errors=True)
    results.mkdir(parents=True)
    offered = repository(a.before or a.packages, a.work)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(a.work)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    disk = a.work / "disk.qcow2"
    subprocess.run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "vmdk", "-b", a.disk.resolve(), disk], check=True)
    checks = []

    def check(name, passed, detail=""):
        checks.append({"name": name, "passed": bool(passed), "detail": detail})
        print("PASS" if passed else "FAIL", name, f"({detail})" if detail else "", flush=True)

    def log_in():
        vm.wait_agent()
        for _ in range(100 * SLOW):
            if vm.sh("pgrep -f sddm-greeter")[0] == 0:
                break
            time.sleep(2)
        vm.wait_text("Password", timeout=60)
        time.sleep(3 * SLOW)
        vm.type(PASSWORD)
        vm.key("ret")
        return wait_desktop(vm, USER)

    def restart():
        """Restart, and wait until the old system is gone."""
        before = vm.sh("cat /proc/sys/kernel/random/boot_id")[1]
        vm.sh("systemd-run --on-active=2 systemctl reboot")
        time.sleep(20)
        while True:
            vm.wait_agent()
            try:
                if vm.sh("cat /proc/sys/kernel/random/boot_id")[1] != before:
                    return
            except (RuntimeError, TimeoutError):
                pass
            time.sleep(5)

    def versions():
        names = " ".join(n for n in offered if not n.startswith("valcon-"))
        return dict(l.split() for l in vm.sh(f"dpkg-query -W -f '${{Package}} ${{Version}}\n' 'valcon-*' {names} 2>/dev/null | awk NF==2")[1].splitlines())

    vm = vm_test.VM("vmware", disk, a.work, results)
    try:
        vm.wait_agent()
        vm.wait_text("Welcome to Valcon", timeout=200)
        answers = {"language": "en_US", "zone": "Asia/Kuala_Lumpur", "layout": "us", "name": "Robin Tester", "user": USER, "password": PASSWORD}
        rc, out = vm.sh(f"echo '{json.dumps(answers)}' | /usr/lib/valcon-setup/apply")
        check("The machine from before the update is set up", rc == 0, out[-200:])
        vm.sh(f"runuser -u {USER} -- sh -c 'mkdir -p ~/.local/state/valcon && touch ~/.local/state/valcon/welcome-seen'")
        restart()
        check("Its owner logs in", log_in())
        cmdline = vm.sh("cat /proc/cmdline")[1]

        # The test's server and key in the place of CAZO's. Debian's servers stay out of it.
        key = f"curl -fsS -o {KEYRING} http://10.0.2.2:{PORT}/key.pgp"
        vm.sh(f"mkdir /root/debian; mv /etc/apt/sources.list.d/debian* /etc/apt/sources.list /root/debian/; "
              f"{key} && sed -i 's|^URIs:.*|URIs: http://10.0.2.2:{PORT}/apt|' {SOURCE}")
        admin = "/usr/lib/valcon-settings/admin updates"
        check("The update source is off until its server is open", "Enabled: no" in vm.sh(f"cat {SOURCE}")[1])
        rc, out = vm.sh(f"{admin} check && {admin} check")
        check("It turns itself on for a server with the right key", rc == 0 and "Enabled: yes" in vm.sh(f"cat {SOURCE}")[1], out[-200:])
        if a.before:
            rc, out = vm.sh(f"{admin} install", timeout=1800 * SLOW)
            check("The update before installs", rc == 0 and all(versions().get(n) == v for n, v in offered.items()), out[-200:])
            restart()
            check("Its owner logs in after the update before", log_in())
            check("The update source stays on", "Enabled: yes" in vm.sh(f"cat {SOURCE}")[1])
            offered = repository(a.packages, a.work)
            vm.sh(key)     # the update brought CAZO's own key back
            rc, out = vm.sh(f"{admin} check")
            check("One look finds the next update", rc == 0, out[-200:])
        old = versions()
        own_files = "find /usr/lib/valcon* -type f ! -name '*.pyc' | sort"
        files = vm.sh(own_files)[1]
        rc, out = vm.sh("apt list --upgradable 2>/dev/null | grep /", user=USER)
        waiting = {l.split("/")[0] for l in out.splitlines()}
        check("The update is offered", waiting == {n for n, v in offered.items() if old.get(n, v) != v}, " ".join(sorted(waiting)))
        vm.sh(f"systemd-run --user -M {USER}@ --collect valcon-settings updates")
        vm.wait_text("update server and its key", "Install", timeout=60)     # what the list calls valcon-archive-keyring
        time.sleep(3 * SLOW)
        vm.screenshot("1-offered")

        rc, out = vm.sh(f"{admin} install", timeout=1800 * SLOW)
        (results / "update.log").write_text(out + "\n")
        new = versions()
        check("The update installs", rc == 0 and all(new.get(n) == v for n, v in offered.items()), str(new.get("valcon-system")))
        check("Every file of it is in place", vm.sh(f"dpkg -V {' '.join(n for n in offered if n != 'valcon-archive-keyring')}")[1] == "")
        rc, out = vm.sh("""cd / && python3 -I - <<'END'
import importlib.util, marshal, pathlib, subprocess
for name in subprocess.run(["dpkg", "-L", "valcon-system"], capture_output=True, text=True).stdout.splitlines():
    if name.endswith(".py"):
        cached = pathlib.Path(importlib.util.cache_from_source(name)).read_bytes()
        source = pathlib.Path(name).read_bytes()
        assert cached[4:16] == bytes([1, 0, 0, 0]) + importlib.util.source_hash(source), name
END""")
        check("Its Python files are compiled anew", rc == 0, out[-200:])
        entries = vm.sh("grep -h '^[[:space:]]*linux[[:space:]]' /boot/grub/grub.cfg")[1].splitlines()
        check("The start menu leaves out the check of the clocks", entries and all("tsc=nowatchdog" in l for l in entries), f"{len(entries)} entries")
        rc, out = vm.sh("ls /etc/apt/preferences.d /etc/apt/sources.list.d; ls /etc/systemd/system/*.wants/thermald.service; /usr/lib/valcon-settings/screen-rest off")
        check("The firmware for laptops has its source, and thermald waits for the login screen", rc == 0 and "valcon-firmware.pref" in out and
              "valcon-firmware.sources" in out and out.count("thermald") == out.count("valcon-background.target.wants/thermald") == 1, out.replace("\n", " "))
        points = json.loads(vm.sh("valcon-undo list --json")[1])
        (results / "undo.json").write_text(json.dumps(points, indent=1) + "\n")

        restart()
        check("The updated system starts, and its owner logs in", log_in())
        now = vm.sh("cat /proc/cmdline")[1]
        check("It starts without the check of the clocks", "tsc=nowatchdog" in now and "tsc=nowatchdog" not in cmdline)
        check("The switch for screens that freeze reaches the start", "amdgpu.dcdebugmask=0x410" in now and "amdgpu.dcdebugmask" not in cmdline)
        rc, out = vm.sh("sysctl -n dev.tty.ldisc_autoload net.core.bpf_jit_harden vm.mmap_rnd_bits; cat /proc/sys/net/ipv[46]/conf/*/accept_redirects | sort -u")
        check("The kernel's settings are in force", out.split() == ["0", "1", "32", "0"], out.replace("\n", " "))
        check("The minimize motion is short", "AnimationDuration=460" in vm.sh("cat /etc/xdg/kwinrc")[1])
        # Both ways that the kernel uses: by the module's name, and as a part that another module needs.
        guard = vm.sh("/usr/lib/valcon/module-guard tls $(uname -r)")[0]
        loaded = vm.sh("{ modprobe tls; modprobe bonding; } 2>/dev/null; lsmod | grep -c ^tls")[1]
        check("The module tls loads only in a Linux without its known hole", loaded == ("1" if guard == 0 else "0"), vm.sh("uname -r")[1])
        rc, out = vm.sh("/usr/lib/valcon/older-linux && systemctl cat apt-daily-upgrade.service | grep older-linux")
        check("The older Linux is looked after", rc == 0 and "ExecStartPost" in out, out[-200:])
        rc, out = vm.sh("cat /proc/sys/kernel/split_lock_mitigate; test -c /dev/ntsync && echo ntsync")
        check("Linux is set up for games", out.split() == ["0", "ntsync"], out.replace("\n", " "))
        failed = vm.sh("systemctl --failed --plain --no-legend; systemctl --user --failed --plain --no-legend", user=USER)[1]
        check("No service failed", not failed, failed)
        vm.sh(f"systemd-run --user -M {USER}@ --collect valcon-settings phone")
        vm.wait_text("Phone link", timeout=60)
        check("Settings opens its changed page", True)
        vm.screenshot("2-after-the-update")

        rc, out = vm.sh("TERM=xterm-256color bash -ic '__valcon_prompt; printf %s \"${PS1@P}\"' 2>/dev/null | cat -v; grep -c '. /usr/share/valcon/bashrc' /root/.bashrc")
        check("Root's terminal has the new design", "31m^B root " in out and out.endswith("1"), out[-200:].replace("\n", " "))   # ^B ends the color for bash

        # What came with files and a package that the image never had.
        program = base64.b64encode(PROGRAM).decode()
        rc, out = vm.sh(f"export HOME=/home/{USER}; cd; mkdir -p Game/EasyAntiCheat Tool; touch Game/Game.exe Game/EasyAntiCheat/EasyAntiCheat_Setup.exe; "
                        f"echo {program} | base64 -d > Tool/Tool.exe; valcon-gaming can-run --json Game/Game.exe", user=USER)
        check("It knows a game's protection against cheating", rc == 0 and "Easy Anti-Cheat" in json.loads(out)["guard"], out[:200])
        vm.sh("pkill -f valcon-settings")
        vm.sh(f"systemd-run --user -M {USER}@ --collect valcon-store /home/{USER}/Tool/Tool.exe")
        vm.wait_text("may run here", timeout=60)
        check("Valcon Store offers to run a program for Windows", True)
        vm.screenshot("3-windows-program")

        # Files that are in no package, such as the list of what opens what: the update puts them in place.
        rc, out = vm.sh("cd /usr/share/valcon-system/files && find . -type f | while read -r f; do cmp $f /$f; done; test -x /usr/local/bin/xdg-open")
        check("The files that are in no package are in place", rc == 0 and out == "", out[-200:])
        vm.sh("pkill -f valcon-store")
        program = base64.b64encode(APPIMAGE).decode()
        vm.sh(f"echo {program} | base64 -d > /home/{USER}/Tool/Tool.AppImage", user=USER)
        vm.sh(f"systemd-run --user -M {USER}@ --collect xdg-open /home/{USER}/Tool/Tool.AppImage")
        vm.wait_text("can run here", timeout=60)
        check("Valcon Store offers to run an AppImage", True)
        vm.screenshot("4-linux-program")

        rc, out = vm.sh("valcon-undo back")
        check("Going back to before the update is planned", rc == 0, out[-200:])
        restart()
        check("The earlier system starts, and its owner logs in", log_in())
        check("It has the earlier versions", versions() == old and vm.sh(own_files)[1] == files)
        vm.screenshot("5-gone-back")
    finally:
        vm.proc.kill()
        vm.proc.wait()
        server.shutdown()
        (results / "results.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(f"{sum(c['passed'] for c in checks)} of {len(checks)} checks passed")
    raise SystemExit(0 if all(c["passed"] for c in checks) else 1)


if __name__ == "__main__":
    main()
