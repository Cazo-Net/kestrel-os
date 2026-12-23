#!/usr/bin/env python3
"""Install and remove the graphics drivers and Blender for real, and compare the system before and after.

../../tests/containers.py runs it in throwaway containers. They have no graphics card, so
this shows that everything lands where it should, not that a card works.
"""
import functools
import hashlib
import http.server
import json
import os
import pathlib
import re
import subprocess
import sys
import tarfile
import tempfile
import threading
import unittest
from unittest import mock

sys.path[:0] = ["/desktop/tests", "/usr/lib/valcon-apps", "/desktop/desktops/kde/includes/usr/lib/valcon"]
from addon_case import AddonCase, WindowCase, sh, snapshot
from valcon_apps import addon
from valcon_apps.addon import Problem
from valcon_graphics import blender, cards, drivers

TOOL = "/usr/bin/valcon-graphics"
KERNEL = sh("ls /lib/modules | sort -V | tail -1").stdout.strip()
FIRMWARE = re.findall(r"^firmware-\S+", pathlib.Path("/desktop/common/packages.list").read_text(), re.M)
PASSWORD = "correct horse\n"


def tool(*args):
    return subprocess.run([TOOL, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True)


def gaming(*args):
    return subprocess.run(["/usr/bin/valcon-gaming", *args], input=PASSWORD, capture_output=True, text=True)


def origin(package):
    """The server that this package's installed version came from."""
    return sh(f"apt-cache policy {package} | sed -n '/^ \\*\\*\\*/{{n;s/.*http[s]*:..//;s/[/ ].*//p}}'").stdout.strip()


class Graphics(AddonCase):
    def install(self, name):
        return self.works(tool("install", name, "--without-card"))

    def remove(self, name):
        self.works(tool("remove", name))
        self.same_as(self.before)

    def test_nothing_is_added_before_it_is_chosen(self):
        out = self.works(tool("status"))
        for line in ("NVIDIA's driver: not installed", "AMD's rendering runtime: not installed", "Blender: not installed"):
            self.assertIn(line, out)
        self.assertNotRegex(sh("cat /etc/apt/sources.list.d/*").stdout, "nvidia|amd")

    def test_nvidia_driver_is_built_and_signed(self):
        out = self.install("nvidia")
        self.assertIn("Restart the computer to use it.", out)
        module = sh(f"modinfo -k {KERNEL} nvidia").stdout
        self.assertIn("license:        Dual MIT/GPL", module)
        self.assertRegex(module, "signer: +DKMS")
        self.assertEqual(sh("stat -c %a /var/lib/dkms/mok.key").stdout, "600\n")
        self.assertIn("nvidia.ko", sh(f"lsinitramfs /boot/initrd.img-{KERNEL}").stdout + sh(f"find /lib/modules/{KERNEL}").stdout)
        # The driver comes from NVIDIA, and everything around it from Debian.
        packages = json.loads(pathlib.Path("/var/lib/valcon-graphics/nvidia.json").read_text())["packages"]
        self.assertEqual({p for p in packages if "nvidia" in origin(p)},
                         {p for p in packages if re.search("nvidia|libcuda|libnvcuvid|libnvoptix", p)})
        self.assertEqual(sh("apt-get -s autoremove | grep ^Remv; apt-get -s dist-upgrade | grep ^Inst").stdout, "")
        self.assertIn("already installed", tool("install", "nvidia", "--without-card").stderr)
        self.remove("nvidia")

    def test_steam_gets_its_part_of_the_driver_when_the_driver_comes_first(self):
        self.install("nvidia")
        self.works(gaming("install"))
        self.assertEqual(sh("dpkg -s nvidia-driver-libs:i386").returncode, 0)
        self.works(tool("remove", "nvidia"))
        self.assertEqual(sh("dpkg -l | grep nvidia").stdout, "")
        self.assertEqual(sh("dpkg -s steam-installer").returncode, 0)
        self.works(gaming("remove", "--delete-games"))
        self.same_as(self.before)

    def test_steam_gets_its_part_of_the_driver_when_steam_comes_first(self):
        self.works(gaming("install"))
        self.install("nvidia")
        self.assertEqual(sh("dpkg -s nvidia-driver-libs:i386").returncode, 0)
        self.works(gaming("remove", "--delete-games"))
        self.assertEqual(sh("dpkg -l | grep i386").stdout, "")
        self.assertEqual(sh(f"modinfo -k {KERNEL} nvidia").returncode, 0)
        self.remove("nvidia")

    def test_what_two_add_ons_use_goes_with_the_last_one(self):
        first, last = addon.Record(drivers.GAMING), drivers.AMD.record()
        for record, package in ((first, "libonig5"), (last, "jq")):
            record.save(finished=True)
            addon.add_packages(record, package)
        self.assertEqual(last["packages"], ["jq", "libjq1"])
        addon.remove_packages(first, "libonig5")
        first.delete()
        last = drivers.AMD.record()
        self.assertEqual(last["packages"], ["jq", "libjq1", "libonig5"])
        addon.remove_packages(last, "jq")
        last.delete()
        self.same_as(self.before)

    def test_a_driver_that_cannot_be_built_is_undone(self):
        broken = pathlib.Path("/etc/dkms/nvidia.conf")
        broken.parent.mkdir(exist_ok=True)
        broken.write_text('MAKE[0]="false"\n')
        result = tool("install", "nvidia", "--without-card")
        broken.unlink()
        self.assertIn("NVIDIA's driver: not added", result.stderr)
        self.same_as(self.before)

    def test_an_interrupted_install_can_be_removed(self):
        for name in ("nvidia", "nvidia-580"):  # from a package source, and from single files
            self.cut_short(TOOL, "install", name, "--without-card", after=20)
            self.assertNotEqual(sh("dpkg --audit").stdout, "")
            self.assertIn(f"{drivers.DRIVERS[name].title}: incomplete", tool("status").stdout)
            self.remove(name)

    def test_an_install_after_an_interruption_cleans_up_first(self):
        self.cut_short(TOOL, "install", "nvidia", "--without-card", after=20)
        self.assertIn("An earlier change was cut short", self.install("mesa"))
        self.assertIn("NVIDIA's driver: not installed", tool("status").stdout)
        self.remove("mesa")
        self.cut_short(TOOL, "install", "mesa", "--without-card", after=2)
        self.remove("mesa")
        self.works(sh("DEBIAN_FRONTEND=noninteractive apt-get install -y mesa-vulkan-drivers"))
        with_vulkan = snapshot()
        self.install("mesa")
        self.cut_short(TOOL, "remove", "mesa", after=1)
        self.works(tool("remove", "mesa"))
        self.same_as(with_vulkan)

    def test_amd_runtime_can_be_loaded(self):
        self.install("amd")
        library = blender.amd_runtime() / "libamdhip64.so.7"
        self.assertEqual(sh(f"LD_LIBRARY_PATH={library.parent} python3 -c 'import ctypes; ctypes.CDLL(\"{library}\")'").stderr, "")
        self.assertEqual(sh("apt-get -s autoremove | grep ^Remv").stdout, "")
        self.remove("amd")

    def test_refusals_change_nothing(self):
        for name in drivers.DRIVERS.keys() - {"hardware"}:  # which is for every computer
            self.assertIn("no graphics card here can use this", tool("install", name).stderr)
        self.assertIn("not installed", tool("remove", "nvidia").stderr)
        self.assertIn("sudo valcon-graphics install nvidia", sh(f"runuser -u worker -- {TOOL} install nvidia").stderr)
        self.assertIn("without sudo", tool("install", "blender").stderr)
        with mock.patch("valcon_apps.addon.is_live", return_value=True), self.assertRaisesRegex(Problem, "Install Valcon"):
            drivers.install(drivers.NVIDIA)
        self.same_as(self.before)

    def test_the_driver_for_older_nvidia_cards_is_built(self):
        self.install("nvidia-580")
        module = sh(f"modinfo -k {KERNEL} nvidia").stdout
        self.assertRegex(module, r"version: +580\.")
        self.assertIn("license:        NVIDIA", module)  # its closed kernel part, which these cards need
        self.assertRegex(module, "signer: +DKMS")
        self.assertEqual(sh("ls -d /var/cache/valcon-*").stdout, "")
        sleep = sh("cat /etc/systemd/system/systemd-suspend.service.d/*").stdout  # this driver refuses to sleep without its own services
        for service in re.search("^Wants=(nvidia-suspend.*)", sleep, re.M)[1].split():
            self.assertTrue(pathlib.Path("/usr/lib/systemd/system", service).exists(), service)
        self.works(sh("which chvt fgconsole"))  # which these services need
        self.assertEqual(sh("apt-get -s autoremove | grep ^Remv; apt-get -s dist-upgrade | grep ^Inst").stdout, "")
        self.assertIn("Remove NVIDIA's driver for older cards first", tool("install", "nvidia", "--without-card").stderr)
        self.works(gaming("install"))
        self.assertEqual(sh("dpkg-query -W -f '${Version}' nvidia-driver-libs:i386").stdout,
                         sh("dpkg-query -W -f '${Version}' nvidia-driver").stdout)
        self.works(gaming("remove", "--delete-games"))
        self.assertEqual(sh("dpkg -l | grep i386").stdout, "")
        self.remove("nvidia-580")

    def test_a_changed_driver_package_is_refused(self):
        pinned = pathlib.Path("/usr/share/valcon-graphics/nvidia-580.list")
        real = pinned.read_text()
        name = "nvidia-vulkan-icd_"
        pinned.write_text(re.sub(rf"^\w{{8}}(\w+  {name}.*_amd64.deb)$", r"00000000\1", real, flags=re.M))
        self.assertNotEqual(pinned.read_text(), real)
        result = tool("install", "nvidia-580", "--without-card")
        pinned.write_text(real)
        self.assertIn("does not match its checksum", result.stderr)
        self.same_as(self.before)

    def test_newer_free_drivers_come_and_go(self):
        self.works(gaming("install"))
        with_games = snapshot()
        self.install("mesa")
        # Only what games use comes from the backports, now and with later updates. The desktop's part stays.
        self.assertEqual(sh("dpkg-query -W -f '${binary:Package} ${Version}\\n' | grep '~bpo' | cut -d' ' -f1").stdout.split(),
                         ["mesa-vulkan-drivers:amd64", "mesa-vulkan-drivers:i386"])
        self.assertEqual(sh("apt-get -s autoremove | grep ^Remv; apt-get -s dist-upgrade | grep ^Inst").stdout, "")
        self.works(tool("remove", "mesa"))
        self.same_as(with_games)
        self.works(gaming("remove", "--delete-games"))
        self.same_as(self.before)

    def with_desktop(self):
        """Add the firmware and graphics drivers that the image has, and that new hardware needs in newer versions."""
        sh("sed -i 's/^Components: main$/Components: main non-free-firmware/' /etc/apt/sources.list.d/debian.sources; apt-get update")
        self.works(sh("DEBIAN_FRONTEND=noninteractive apt-get install -y " + " ".join(FIRMWARE) + " libgl1-mesa-dri libglx-mesa0 "
                      "libegl-mesa0 mesa-va-drivers mesa-vulkan-drivers"))
        return snapshot()

    def core(self):
        """The version of the core that starts next."""
        return drivers.next_core()

    def test_support_for_new_hardware_comes_and_goes(self):
        desktop = self.with_desktop()
        self.works(tool("install", "hardware"))
        self.assertTrue(pathlib.Path(f"/boot/vmlinuz-{self.core()}").exists())
        self.assertTrue(pathlib.Path(f"/boot/initrd.img-{self.core()}").exists())
        self.assertNotEqual(self.core(), KERNEL)
        self.assertIn(f"linux-image-{KERNEL}\n", sh("apt-mark showmanual").stdout)
        newer = sh("dpkg-query -W -f '${Package} ${Version}\\n' | grep '~bpo' | cut -d' ' -f1").stdout.split()
        self.assertLessEqual({*FIRMWARE, "mesa-libgallium", "libgbm1"} - {"firmware-sof-signed"}, {*newer})
        self.assertNotIn("mesa-vulkan-drivers", newer)
        self.assertEqual({name for name in newer if not drivers.NEWER.match(name)}, set())
        # Mesa's newer version does without this library. KWin still needs it on the desktop.
        self.assertEqual(sh("apt-get -s autoremove | grep ^Remv | grep -v libwayland-server0; apt-get -s dist-upgrade | grep ^Inst").stdout, "")
        # The newer drivers for games use the same package source, whichever goes first.
        self.works(tool("install", "mesa", "--without-card"))
        self.works(tool("remove", "hardware"))
        self.assertEqual(self.core(), KERNEL)
        self.assertEqual(sh("dpkg-query -W -f '${Package} ${Version}\\n' | grep '~bpo' | cut -d' ' -f1").stdout, "mesa-vulkan-drivers\n")
        self.assertIn("-backports/", sh("apt-cache policy mesa-vulkan-drivers").stdout)
        self.works(tool("remove", "mesa"))
        self.same_as(desktop)

    def test_support_for_new_hardware_takes_nvidia_s_driver_along(self):
        for driver in ("nvidia", "nvidia-580"):
            self.install(driver)
            self.works(tool("install", "hardware"))
            newer = self.core()
            for kernel in (newer, KERNEL):
                self.assertRegex(sh(f"modinfo -k {kernel} nvidia").stdout, "signer: +DKMS")
            self.works(tool("remove", "hardware"))
            self.assertEqual(self.core(), KERNEL)
            self.assertEqual(sh(f"modinfo -k {KERNEL} nvidia").returncode, 0)
            self.assertFalse(pathlib.Path("/lib/modules", newer).exists())
            self.remove(driver)

    def test_new_hardware_first_and_then_nvidia_s_driver(self):
        self.works(tool("install", "hardware"))
        self.install("nvidia")
        self.assertRegex(sh(f"modinfo -k {self.core()} nvidia").stdout, "signer: +DKMS")
        self.works(tool("remove", "nvidia"))
        self.remove("hardware")

    def test_interrupted_support_for_new_hardware_can_be_removed(self):
        desktop = self.with_desktop()
        for word, after in (("Unpacking", 5), ("Setting up", 4)):
            self.cut_short(TOOL, "install", "hardware", after=after, word=word)
            self.works(tool("remove", "hardware"))
            self.same_as(desktop)

    def test_an_interrupted_way_back_from_new_hardware_can_be_finished(self):
        desktop = self.with_desktop()
        self.works(tool("install", "hardware"))
        for after in (1, 6):
            self.cut_short(TOOL, "remove", "hardware", after=after)
            self.assertTrue(any(pathlib.Path("/boot").glob("vmlinuz-*")))
        self.works(tool("remove", "hardware"))
        self.same_as(desktop)

    def test_the_boot_menu_offers_a_start_without_a_graphics_driver(self):
        # A container has no disk of its own to start from, so this stands in for the part of GRUB that asks for it.
        probe, menu = pathlib.Path("/usr/sbin/grub-probe"), pathlib.Path("/boot/grub/grub.cfg")
        probe.rename("/usr/sbin/grub-probe.real")
        probe.write_text("""#!/bin/sh
            case "$*" in
            *target=device*) echo /dev/sda2 ;;
            *target=fs_uuid*) echo 0c5a-11 ;;
            *target=fs*) echo ext2 ;;
            *target=partmap*) echo gpt ;;
            esac""")
        probe.chmod(0o755)
        menu.parent.mkdir(exist_ok=True)
        sh("update-grub")
        text = menu.read_text()
        entries = re.findall(r"^menuentry '(.*?)'.*?^}", text, re.M | re.S)
        self.assertEqual(entries[1:], ["Valcon OS (if the screen stays black)"])
        added = text[text.index("menuentry 'Valcon OS (if"):]
        for option in ("root=", "nomodeset", "modprobe.blacklist=nvidia,"):
            self.assertRegex(added, rf"linux\s+/boot/vmlinuz-{re.escape(KERNEL)} .*{option}")
        self.assertIn(f"/boot/initrd.img-{KERNEL}", added)
        self.assertNotIn("nomodeset", text[:text.index("menuentry 'Valcon OS (if")])

    def test_which_driver_fits_which_card(self):
        rtx, gtx1080, gtx680 = (cards.Card("NVIDIA", cards.NVIDIA, device, "nouveau") for device in (0x1f08, 0x1b80, 0x1180))
        radeon, intel = cards.Card("AMD", cards.AMD, 0x744c, "amdgpu"), cards.Card("Intel", cards.INTEL, 0x3e92, "i915")
        vmware = cards.Card("VMware", cards.VMWARE, 0x405, "vmwgfx")
        for found, expected in (([rtx], ["nvidia"]), ([rtx, rtx], ["nvidia"]), ([gtx1080], ["nvidia-580"]),
                                ([gtx1080, rtx], ["nvidia-580"]), ([radeon], ["mesa"]), ([intel], ["mesa"]),
                                ([intel, rtx], ["mesa", "nvidia"]), ([gtx680], ["mesa"]), ([vmware], [])):
            with mock.patch("valcon_graphics.cards.cards", return_value=found):
                self.assertEqual([driver.name for driver in drivers.for_games()], expected, found)
                for name in expected:
                    self.assertTrue(drivers.fits(drivers.DRIVERS[name]))
        self.assertIn("too old", drivers.advice(gtx680))
        # A card that is newer than Valcon's kernel, and one whose driver was left out on purpose.
        rtx5070, arc = cards.Card("NVIDIA", cards.NVIDIA, 0x2f04, ""), cards.Card("Intel", cards.INTEL, 0xb080, "")
        with mock.patch("valcon_graphics.cards.cards", return_value=[rtx5070]):
            self.assertEqual([driver.name for driver in drivers.for_games()], ["nvidia"])
        self.assertEqual(drivers.brief(rtx5070), "No driver yet")
        self.assertIn("NVIDIA's own driver can run it", drivers.advice(rtx5070))
        self.assertIn("A newer Linux can help", drivers.advice(arc))
        with mock.patch("pathlib.Path.read_text", return_value="quiet splash nomodeset"):
            for card in (arc, cards.Card("QEMU", 0x1234, 0x1111, "")):
                self.assertFalse(drivers.too_new(card))
                self.assertIn("You started Valcon without this card's driver", drivers.advice(card))
        self.assertEqual(cards.fastest([intel, radeon, rtx5070]), rtx5070)
        self.assertNotIn("too old", drivers.advice(gtx1080))
        self.assertIn("Accelerate 3D graphics", drivers.too_slow([vmware]))


class Site(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


class Blender(unittest.TestCase):
    """Blender comes from a stand-in for its makers' site here, with small archives."""

    def setUp(self):
        self.place = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.site = self.place / "site"
        self.site.mkdir()
        server = self.enterContext(http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(Site, directory=self.site)))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        data = self.place / "data"
        home = data / "valcon-graphics"
        self.enterContext(mock.patch.multiple(
            blender, SITE=f"http://127.0.0.1:{server.server_port}/", HOME=home, CHOSEN=home / "card-chosen",
            ENTRY=data / "applications/blender.desktop", ICON=data / "icons/blender.svg"))
        self.enterContext(mock.patch("os.geteuid", return_value=1000))

    def publish(self, version, checksum=None):
        name = f"blender-{version}-linux-x64"
        with tempfile.TemporaryDirectory() as folder:
            place = pathlib.Path(folder, name)
            place.mkdir()
            (place / "blender").write_text(f"#!/bin/sh\necho Blender {version} \"$@\"\n")
            (place / "blender").chmod(0o755)
            (place / "blender.svg").write_text("<svg/>")
            (place / "blender.desktop").write_text("[Desktop Entry]\nName=Blender\nExec=blender %f\nIcon=blender\n")
            with tarfile.open(self.site / f"{name}.tar.xz", "w:xz") as tar:
                tar.add(place, name)
        real = hashlib.sha256((self.site / f"{name}.tar.xz").read_bytes()).hexdigest()
        (self.site / f"blender-{version}.sha256").write_text(f"{'0' * 64}  blender-{version}-windows-x64.zip\n"
                                                             f"{checksum or real}  {name}.tar.xz\n")

    def test_blender_is_added_updated_and_removed(self):
        self.publish("5.2.9")
        blender.install()
        self.assertEqual(blender.version(), "5.2.9")
        self.assertIn("Exec=valcon-graphics blender %f", blender.ENTRY.read_text())
        self.publish("5.2.10")  # newer than 5.2.9, although it sorts before it
        blender.install()
        self.assertEqual([p.name for p in blender.HOME.iterdir()], ["blender-5.2.10-linux-x64"])
        blender.remove()
        self.assertEqual([p for p in blender.HOME.parent.rglob("*") if p.is_file()], [])

    def test_a_changed_download_is_refused(self):
        self.publish("5.2.9")
        blender.install()
        self.publish("5.2.10", checksum="f" * 64)
        with self.assertRaisesRegex(Problem, "does not match its checksum"):
            blender.install()
        self.assertEqual([p.name for p in blender.HOME.iterdir()], ["blender-5.2.9-linux-x64"])

    def test_blender_starts_with_full_power(self):
        self.publish("5.2.9")
        blender.install()
        with mock.patch.object(blender, "start_unit") as power, mock.patch("os.execvp") as start:
            blender.start(["a.blend"])
        power.assert_called_once_with("valcon-full-power", os.getpid())
        self.assertEqual(subprocess.run(start.call_args.args[1], capture_output=True, text=True).stdout, "Blender 5.2.9 a.blend\n")

    def test_blender_is_not_replaced_while_it_runs(self):
        self.publish("5.2.9")
        blender.install()
        program = blender.folder() / "blender"
        program.write_bytes(pathlib.Path("/bin/sleep").read_bytes())
        running = subprocess.Popen([program, "60"])
        self.publish("5.2.10")
        try:
            for change in (blender.install, blender.remove):
                with self.assertRaisesRegex(Problem, "Close Blender first"):
                    change()
        finally:
            running.kill()
            running.wait()


class Window(WindowCase):
    RTX_2060 = cards.Card("NVIDIA GeForce RTX 2060", cards.NVIDIA, 0x1f08, "nouveau")
    RTX_5070 = cards.Card("NVIDIA GeForce RTX 5070", cards.NVIDIA, 0x2f04, "")
    RADEON = cards.Card("AMD Radeon RX 7900 XT", cards.AMD, 0x744c, "amdgpu")
    VMWARE = cards.Card("SVGA II Adapter", cards.VMWARE, 0x405, "vmwgfx")

    def open(self, *found, drawn_by="a card", version=""):
        from valcon_graphics import window
        self.enterContext(mock.patch.multiple(window, TOOL=str(self.tool), AS_ROOT="env"))
        self.enterContext(mock.patch.multiple(window.cards, cards=lambda: [*found], renderer=lambda: drawn_by))
        self.version = self.enterContext(mock.patch.object(window.blender, "version", return_value=version))
        self.enterContext(mock.patch.object(drivers, "other_core", return_value=False))  # a container runs its host's core
        self.window = window.Window()
        self.window.show()
        self.addCleanup(self.window.deleteLater)

    def test_the_window_offers_the_driver_that_fits(self):
        self.open(self.RTX_2060)
        self.assertIn("GeForce RTX 2060\n", self.reads())
        self.press("Get NVIDIA's driver")
        self.press("What it changes")
        self.assertIn("mostly closed source", self.reads())
        self.press("Back")
        self.answers("== Getting NVIDIA's driver", "%% 0.5 Installing", then=f"while [ ! -e {self.place}/seen ]; do sleep .1; done")
        self.press("Get it")
        self.until("50%")
        self.assertIn("GeForce RTX 2060\n", self.reads())
        self.assertFalse(self.window.strip.isEnabled())
        with mock.patch.object(drivers, "waiting", return_value=True):
            (self.place / "seen").touch()
            self.until("Done.")
            self.assertEqual(self.called()[0], "--progress install nvidia")
            self.button("Restart")

    def test_the_window_offers_a_driver_to_a_card_that_has_none(self):
        self.open(self.RTX_5070, drawn_by="")
        self.assertIn("No driver runs this card now. The processor draws the screen", self.reads())
        self.button("Get NVIDIA's driver")

    def test_the_window_shows_the_code_for_secure_boot(self):
        with mock.patch.multiple(drivers, waiting=lambda: True, blocked=lambda: True):
            self.open(self.RTX_2060)
            self.answers("Code: 12345678")
            self.press("Let Secure Boot accept it")
            self.until("12345678")
            self.assertEqual(self.called()[0], "approve")
            self.press("Later")
            self.button("Let Secure Boot accept it")

    def test_the_window_offers_a_newer_linux_for_a_card_without_a_driver(self):
        self.open(cards.Card("Intel Arc B770", cards.INTEL, 0xe220, ""), drawn_by="llvmpipe (LLVM 19.1.7, 256 bits)")
        self.press("Get newer Linux")
        self.assertIn("newer than Valcon", self.reads())
        self.press("Get it")
        with mock.patch.multiple(drivers, other_core=lambda: True, next_core=lambda: "7.3.4+deb13-amd64"):
            self.until("Done.")
            self.assertIn("Restart the computer to change to Linux 7.3.4.", self.reads())
            self.button("Restart")
        self.assertEqual(self.called()[0], "--progress install hardware")

    def test_the_window_says_why_something_did_not_work(self):
        self.open(self.RADEON)
        self.press("Get newer drivers")
        self.answers("== Getting newer drivers", "== Removing newer drivers", "Newer drivers for games: not added. The disk is full.", code=1)
        self.press("Get it")
        self.until("That didn't work")
        self.assertIn("not added. The disk is full.", self.reads())
        self.press("Back")
        self.until("Get newer drivers")

    def test_the_window_brings_blender_and_takes_it_away(self):
        self.open(drawn_by="")
        self.assertIn("No graphics card was found.", self.reads())
        self.press("Get Blender")
        self.answers(*(f"== {title}" for title, _, _ in blender.STEPS))
        self.version.return_value = "5.2.6"
        self.press("Get Blender")
        self.until("Open Blender")
        self.assertEqual(self.called()[0], "--progress install blender")
        self.version.return_value = ""
        self.press("Remove Blender")
        self.press("Remove")
        self.until("Get Blender")
        self.assertEqual(self.called()[0], "remove blender")

    def test_the_window_explains_a_virtual_machine_without_3d(self):
        self.open(self.VMWARE, drawn_by="llvmpipe (LLVM 19.1.7, 256 bits)")
        self.assertIn('turn on "Accelerate 3D graphics"', self.reads())
        self.assertNotIn("driver", "".join(line for line in self.reads().splitlines() if line.startswith("Get")))


if __name__ == "__main__":
    unittest.main(verbosity=2)
