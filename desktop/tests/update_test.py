#!/usr/bin/env python3
"""Bring an update to a Valcon that is already installed, the way its owner does.

    update_test.py DISK PACKAGES IMAGE [--before EARLIER]
                                       DISK: Valcon.vmdk of a ready-made machine from the image that people installed
                                       PACKAGES: a folder with the .deb files of the update
                                       and of the Debian packages that it needs
                                       IMAGE: the list of the update's image, from packaging/image-update.py list
                                       EARLIER: the same for the update before, which is installed first

In the end, each file that the image has has to be the same on the machine, except those that were already different before
the update, because the machine or its owner changed them. A server on this computer offers the packages, signed with a key made for the test. The machine finds them,
installs them from Settings, restarts, and goes back to before the update. The disk itself is
not changed. Needs apt-utils, gpg, qemu-utils and what vm_test.py needs. Results go to tests/results/update/.
"""
import argparse, functools, http.server, json, os, pathlib, re, shutil, subprocess, threading, time

import vm_test
from install_test import SLOW, wait_desktop

USER, PASSWORD = vm_test.USER, vm_test.PASSWORD
KEYRING, SOURCE = "/usr/share/keyrings/valcon-archive-keyring.pgp", "/etc/apt/sources.list.d/valcon.sources"
PORT = 8791
LISTS = vm_test.TOP / "packaging/images"
# Names the files that are not as in a list, on the machine.
COMPARE = """
import hashlib, os, sys, urllib.request
for line in urllib.request.urlopen(sys.argv[1]).read().decode().splitlines():
    what, mode, value, name = line.split("\\t")
    if what in ("file", "changed"):
        try:
            now = "->" + os.readlink(name) if os.path.islink(name) else hashlib.sha256(open(name, "rb").read()).hexdigest()
            right = now == value and (mode == "link" or format(os.stat(name).st_mode & 0o7777, "04o") == mode.split()[0])
        except OSError:
            right = False
        if not right:
            print(name)
"""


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
    p.add_argument("image", type=pathlib.Path)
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

    def differ(name):
        """The files on the machine that are not as in this list."""
        rc, out = vm.sh(f"python3 -I /root/compare.py http://10.0.2.2:{PORT}/{name}.list", timeout=600 * SLOW)
        if rc:
            raise RuntimeError(out)
        return set(out.splitlines())

    def names(file, what):
        return {line.split("\t")[3] for line in file.read_text().splitlines() if line.split("\t")[0] in what}

    first = min(LISTS.glob("*.list"), key=lambda file: [int(n) for n in re.findall(r"\d+", file.stem)])
    shutil.copy(first, a.work / "first.list")
    shutil.copy(a.image, a.work / "image.list")
    gone = names(first, ("file", "changed")) - names(a.image, ("file", "changed"))

    vm = vm_test.VM("vmware", disk, a.work, results)
    try:
        vm.wait_agent()
        vm.wait_text("Welcome to Valcon", timeout=200)
        answers = {"language": "en_US", "zone": "Asia/Kuala_Lumpur", "layout": "us", "name": "Robin Tester", "user": USER, "password": PASSWORD}
        rc, out = vm.sh(f"echo '{json.dumps(answers)}' | /usr/lib/valcon-setup/apply")
        check("The machine from before the update is set up", rc == 0, out[-200:])
        vm.sh(f"runuser -u {USER} -- sh -c 'mkdir -p ~/.local/state/valcon && touch ~/.local/state/valcon/welcome-seen'")
        # Without KVM, the screen would lock itself before the test looks at it.
        vm.sh(f"runuser -u {USER} -- kwriteconfig6 --file kscreenlockerrc --group Daemon --key Autolock false")
        restart()
        check("Its owner logs in", log_in())

        # The test's server and key in the place of CAZO's. Debian's servers stay out of it.
        key = f"curl -fsS -o {KEYRING} http://10.0.2.2:{PORT}/key.pgp"
        vm.sh(f"mkdir /root/debian; mv /etc/apt/sources.list.d/debian* /etc/apt/sources.list /root/debian/; "
              f"{key} && sed -i 's|^URIs:.*|URIs: http://10.0.2.2:{PORT}/apt|' {SOURCE}")
        vm.sh(f"cat > /root/compare.py <<'END'\n{COMPARE}\nEND")
        own = differ("first")
        (results / "different-before.txt").write_text("\n".join(sorted(own)) + "\n")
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
        files, earlier = vm.sh(own_files)[1], differ("first")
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
        points = json.loads(vm.sh("valcon-undo list --json")[1])
        (results / "undo.json").write_text(json.dumps(points, indent=1) + "\n")

        restart()
        check("The updated system starts, and its owner logs in", log_in())
        vm.sh(f"systemd-run --user -M {USER}@ --collect valcon-settings phone")
        vm.wait_text("Phone link", timeout=60)
        check("Settings opens its changed page", True)
        vm.screenshot("2-after-the-update")
        wrong = differ("image") - own
        check("Every file is as in the new image", not wrong, " ".join(sorted(wrong))[:500])
        # Not what is found through a link that took the place of the folder.
        rc, out = vm.sh(f'for f in {" ".join(sorted(gone))}; do d=$(dirname "$f"); [ "$(realpath -m "$d")" = "$d" ] && ls -d "$f" 2>/dev/null; done')
        check("What the new image no longer has is gone", not set(out.splitlines()) - own, out[-500:])
        accounts = names(a.image, ("user",))
        check("The accounts of its services are there", accounts <= set(vm.sh("cut -d: -f1 /etc/passwd")[1].split()))
        moved = {line.split("\t")[3] for line in a.image.read_text().splitlines() if line.startswith("diversion")}
        there = set(vm.sh("dpkg-divert --list | sed -n 's/^.*diversion of \\(.*\\) to .*/\\1/p'")[1].splitlines())
        check("Files of Debian's that Valcon replaces are out of the way", moved <= there, " ".join(sorted(moved - there))[:500])
        early = [name for name in names(a.image, ("file",)) if name.startswith("/usr/share/plymouth/themes/valcon/")]
        rc, out = vm.sh("mkdir -p /root/early; for i in /boot/initrd.img-*; do unmkinitramfs $i /root/early/$(basename $i); done; "
                        f"for f in {' '.join(early)}; do find /root/early -path \"*$f\" -exec cmp $f {{}} \\; ; done", timeout=600 * SLOW)
        check("The boot screen is the new one", out == "", out[-300:])
        rc, out = vm.sh("env -u LANG LC_ALL=C.UTF-8 grub-mkconfig 2>/dev/null | diff - /boot/grub/grub.cfg; diff -r /usr/share/grub/themes/valcon /boot/grub/themes/valcon")
        check("The boot menu is the new one", out == "", out[-300:])
        failed = vm.sh("systemctl --failed --plain --no-legend; systemctl --user --failed --plain --no-legend", user=USER)[1]
        check("No service failed", not failed, failed)

        rc, out = vm.sh("valcon-undo back")
        check("Going back to before the update is planned", rc == 0, out[-200:])
        restart()
        check("The earlier system starts, and its owner logs in", log_in())
        check("It has the earlier versions", versions() == old and vm.sh(own_files)[1] == files)
        check("Its files are as before", differ("first") == earlier)
        vm.screenshot("3-gone-back")
    finally:
        vm.proc.kill()
        vm.proc.wait()
        server.shutdown()
        (results / "results.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(f"{sum(c['passed'] for c in checks)} of {len(checks)} checks passed")
    raise SystemExit(0 if all(c["passed"] for c in checks) else 1)


if __name__ == "__main__":
    main()
