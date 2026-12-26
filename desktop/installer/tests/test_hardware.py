"""Tests for the hardware check, on made-up computers. Run: python3 -m unittest discover -s desktop/installer/tests"""
import json
import pathlib
import re
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parents[1] / "includes/usr/share/valcon"))
sys.dont_write_bytecode = True
import hardware as h


def pci(slot, kind, name, driver=""):
    text = f"Slot:\t{slot}\nClass:\tSomething [{kind}]\nVendor:\tMaker [8086]\nDevice:\t{name} [1234]\n"
    return text + (f"Driver:\t{driver}\n" if driver else "")


def disk(name="/dev/sda", size=500, **more):
    return {"name": name, "type": "disk", "size": size * 10**9, "ro": False, "model": "Fast", "mountpoints": [None], **more}


class HardwareCheck(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = pathlib.Path(folder.name)
        self.asked = set()
        self.pci, self.disks, self.healthy, self.networks, self.drawing = [], [disk()], True, "", ""
        self.put("proc/meminfo", "MemTotal:       16000000 kB\n")

    def put(self, path, text=""):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def link(self, path, target):
        (self.root / target).mkdir(parents=True, exist_ok=True)
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.symlink_to(self.root / target)

    def run_command(self, *words):
        self.asked.add(words[0])
        if words[0] == "lspci":
            return "\n".join(self.pci)
        if words[0] == "lsblk":
            return json.dumps({"blockdevices": self.disks})
        if "smartctl" in words:
            return "" if self.healthy is None else json.dumps({"smart_status": {"passed": self.healthy}})
        if words[0] == "busctl":
            return self.drawing
        return self.networks if words[0] == "nmcli" else ""

    def look(self, installed=False):
        self.rows = h.check(h.Computer(self.root, self.run_command, installed))
        return {name: (state, text) for name, state, text in self.rows}

    def test_good_laptop(self):
        self.pci = [pci("0000:00:02.0", "0300", "Picture", "i915"), pci("0000:00:14.3", "0280", "Radio", "iwlwifi"),
                    pci("0000:00:1f.3", "0403", "Audio", "snd_hda_intel"), pci("0000:00:00.0", "0600", "Bridge")]
        self.link("sys/class/drm/renderD128/device", "sys/devices/0000:00:02.0")
        self.put("sys/class/net/wlp0/phy80211")
        self.networks = "home\n\nhome\noffice\n"
        self.put("proc/asound/pcm", "00-00: ALC257 Analog : ALC257 Analog : playback 1 : capture 1\n")
        self.put("sys/class/dmi/id/chassis_type", "10\n")
        self.put("proc/bus/input/devices", 'N: Name="SYNA Touchpad"\n')
        seen = self.look()
        self.assertEqual(seen["Graphics"], (h.WORKS, "Maker Picture. With 3D."))
        self.assertEqual(seen["Wi-Fi"], (h.WORKS, "It sees 2 networks nearby."))
        self.assertEqual(seen["Disk sda"][0], h.WORKS)
        self.assertEqual(seen["Sound"][0], h.UNSURE)
        self.assertEqual(seen["Touchpad"][0], h.WORKS)
        self.assertEqual(seen["Sleep"][0], h.UNSURE)
        self.assertNotIn("Other devices", seen)
        self.assertEqual(h.verdict(self.rows), "This computer is ready for Valcon")

    def test_wifi_without_a_driver_comes_first(self):
        self.pci = [pci("0000:02:00.0", "0280", "BCM4360")]
        self.assertIn("Maker BCM4360", self.look()["Wi-Fi"][1])
        self.assertEqual(self.rows[0][:2], ("Wi-Fi", h.FAILS))
        self.assertIn("1 thing won't work", h.verdict(self.rows))

    def test_wifi_without_firmware_has_a_driver_but_no_radio(self):
        self.pci = [pci("0000:02:00.0", "0280", "Radio", "iwlwifi")]
        self.assertEqual(self.look()["Wi-Fi"][0], h.FAILS)

    def test_wifi_switched_off(self):
        self.put("sys/class/net/wlp0/phy80211")
        self.put("sys/class/rfkill/rfkill0/type", "wlan\n")
        self.put("sys/class/rfkill/rfkill0/hard", "1\n")
        self.assertIn("switched off", self.look()["Wi-Fi"][1])

    def test_wifi_turned_off(self):
        self.put("sys/class/net/wlp0/phy80211")
        self.put("sys/class/rfkill/rfkill0/type", "wlan\n")
        self.put("sys/class/rfkill/rfkill0/soft", "1\n")
        self.assertIn("flight mode", self.look()["Wi-Fi"][1])

    def test_what_is_not_there_is_one_row(self):
        self.assertTrue(self.look()["Not found"][1].startswith("Wi-Fi, Sound, Bluetooth, Camera. "))
        self.assertIn("ready", h.verdict(self.rows))

    def test_disk_hidden_by_raid_mode(self):
        self.disks, self.pci = [], [pci("0000:00:17.0", "0104", "RST", "vmd")]
        self.assertIn("AHCI", self.look()["Disk"][1])
        self.assertIn("can't be installed", h.verdict(self.rows))

    def test_the_live_stick_is_not_a_disk_to_install_on(self):
        self.disks = [disk("/dev/sdb", 32, children=[{"name": "/dev/sdb1", "mountpoints": ["/run/live/medium"]}])]
        self.assertEqual(self.look()["Disk"][0], h.FAILS)

    def test_small_disk(self):
        self.disks = [disk(size=8)]
        self.assertIn("Too small", self.look()["Disk sda"][1])
        self.disks.append(disk("/dev/sdb"))
        self.assertNotIn("Disk sda", self.look())
        self.assertIn("ready", h.verdict(self.rows))

    def test_failing_and_silent_disks(self):
        self.healthy = False
        self.assertEqual(self.look()["Disk sda"][0], h.FAILS)
        self.assertIn("can't be installed", h.verdict(self.rows))
        self.healthy = None
        self.assertEqual(self.look()["Disk sda"][0], h.WORKS)

    def test_memory(self):
        for kb, state in ((1_000_000, h.FAILS), (1_950_000, h.PARTLY), (3_900_000, h.WORKS)):
            self.put("proc/meminfo", f"MemTotal: {kb} kB\n")
            self.assertEqual(self.look()["Memory"][0], state, kb)

    def test_the_installer_accepts_the_same_memory(self):
        """Calamares takes 5% less than its setting. This check must not promise more than that."""
        settings = (pathlib.Path(__file__).parents[1] / "includes/etc/calamares/modules/welcome.conf").read_text()
        needed = float(re.search(r"requiredRam: ([\d.]+)", settings)[1]) * 0.95
        self.assertGreaterEqual(h.LEAST_MEMORY, needed)
        self.assertLess(h.LEAST_MEMORY - needed, 0.01)
        self.assertIn(f"requiredStorage: {h.SMALLEST_DISK}\n", settings)

    def test_disk_that_is_too_large_for_bios(self):
        self.disks = [disk(size=4000)]
        self.assertIn("begins with UEFI", self.look()["Disk sda"][1])
        self.assertIn("can't be installed", h.verdict(self.rows))
        self.disks.append(disk("/dev/sdb"))
        self.assertEqual(self.look()["Disk sda"][0], h.FAILS)
        self.assertIn("1 thing won't", h.verdict(self.rows))
        (self.root / "sys/firmware/efi").mkdir(parents=True)
        self.assertEqual(self.look()["Disk sda"][0], h.WORKS)

    def test_graphics_without_3d(self):
        self.pci = [pci("0000:01:00.0", "0300", "GeForce", "nouveau"), pci("0000:02:00.0", "0302", "New card")]
        self.look()
        self.assertEqual([r[1] for r in self.rows if r[0] == "Graphics"], [h.PARTLY, h.PARTLY])

    def test_graphics_without_a_driver(self):
        self.pci = [pci("0000:01:00.0", "0300", "New card"),
                    pci("0000:02:00.0", "0300", "GeForce").replace("Maker", "NVIDIA Corporation")]
        for options, why in (("quiet", "no driver fits this card"), ("quiet nomodeset", "you started without its driver")):
            self.put("proc/cmdline", options)
            self.look()
            other, nvidia = [text for name, _, text in self.rows if name == "Graphics"]
            self.assertIn(why, other)
            self.assertNotIn("NVIDIA's own driver", other)
            self.assertIn(why, nvidia)
            self.assertIn("NVIDIA's own driver", nvidia)

    def test_graphics_drawn_in_software(self):
        self.pci = [pci("0000:00:01.0", "0300", "Virtual", "virtio-pci")]
        self.link("sys/class/drm/renderD128/device", "sys/devices/virtio0")
        self.assertEqual(self.look()["Graphics"][0], h.WORKS)
        for self.drawing in ("OpenGL renderer string: llvmpipe (LLVM 19.1.7)", "Compositing Type: QPainter"):
            self.assertIn("without fast 3D", self.look()["Graphics"][1])

    def test_sound_only_through_the_monitor(self):
        self.put("proc/asound/pcm", "00-03: HDMI 0 : HDMI 0 : playback 1\n")
        self.assertEqual(self.look()["Sound"][0], h.PARTLY)

    def test_camera_behind_intels_image_processor(self):
        self.put("sys/class/video4linux/video0/name", "Intel IPU6 ISYS Capture 0\n")
        self.put("sys/class/video4linux/v4l-subdev0/name", "Intel IPU6 CSI2 0\n")
        self.assertEqual(self.look()["Camera"][0], h.FAILS)
        self.put("sys/class/video4linux/v4l-subdev1/name", "ov2740 10-0036\n")
        self.assertEqual(self.look()["Camera"][0], h.UNSURE)
        self.assertIn("Firefox", self.look()["Camera"][1])
        self.put("sys/class/video4linux/video0/name", "Intel IPU7 ISYS Capture 0\n")
        self.assertEqual(self.look()["Camera"][0], h.FAILS)
        self.put("sys/class/video4linux/video1/name", "USB Camera\n")
        self.assertIn("The driver works", self.look()["Camera"][1])

    def test_secure_boot(self):
        self.put("sys/firmware/efi/efivars/SecureBoot-8be4", "\x06\0\0\0\x01")
        self.assertIn("Secure Boot on", self.look()["Starting up"][1])

    def test_usb_device_without_a_driver(self):
        self.put("sys/bus/usb/devices/1-2/product", "Finger Reader\n")
        self.put("sys/bus/usb/devices/1-2:1.0/bInterfaceClass", "ff\n")
        self.put("sys/bus/usb/devices/1-3/product", "Keyboard\n")
        self.link("sys/bus/usb/devices/1-3:1.0/driver", "sys/bus/usb/drivers/usbhid")
        text = self.look()["Other devices"][1]
        self.assertIn("Finger Reader", text)
        self.assertNotIn("Keyboard", text)

    def test_an_installed_system(self):
        """No password, no word about installing, and nothing fails that only matters before it."""
        self.disks, self.healthy = [disk(size=8), disk("/dev/sdb")], False
        self.put("proc/meminfo", "MemTotal: 1000000 kB\n")
        self.put("proc/asound/pcm", "00-00: ALC257 Analog : ALC257 Analog : playback 1 : capture 1\n")
        self.put("sys/class/dmi/id/chassis_type", "10\n")
        self.pci = [pci("0000:01:00.0", "0300", "GeForce", "nouveau")]
        seen = self.look(installed=True)
        self.assertNotIn("sudo", self.asked)
        self.assertEqual([seen[name][0] for name in ("Disk sda", "Disk sdb", "Memory", "Graphics")], [h.WORKS, h.WORKS, h.PARTLY, h.PARTLY])
        self.assertEqual(h.verdict(self.rows, True), "2 things work only partly")
        self.disks, self.pci = [], [pci("0000:00:17.0", "0104", "RST", "vmd"), pci("0000:02:00.0", "0280", "Radio")]
        self.assertEqual(self.look(installed=True)["Disk"][0], h.UNSURE)
        self.assertEqual(h.verdict(self.rows, True), "1 thing doesn't work")
        for text in [*seen.values(), *((state, text) for _, state, text in self.rows)]:
            self.assertNotRegex(text[1], "(?i)install|this window|test sound")
        self.put("proc/meminfo", "MemTotal: 16000000 kB\n")
        self.pci = []
        self.look(installed=True)
        self.assertEqual(h.verdict(self.rows, True), "No faults found")

    def test_a_broken_check_does_not_stop_the_others(self):
        self.disks = "nonsense"
        self.assertEqual(self.look()["Disks"][0], h.UNSURE)


if __name__ == "__main__":
    unittest.main()
