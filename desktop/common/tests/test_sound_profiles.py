#!/usr/bin/env python3
"""Load Valcon's sound profiles for SoundWire with Debian's sound library, for pretended sound cards.

It shows that a laptop with these chips gets its speakers and microphones offered, not that they sound.
"""
import ctypes
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = pathlib.Path(__file__).resolve().parent
DEBIAN = pathlib.Path("/usr/share/alsa/ucm2")
OURS = HERE.parent / "includes/usr/share/alsa/ucm2/valcon-soundwire"
# What Linux tells about real laptops' cards (sound/soc/sdw_utils), and where the speakers are.
CARDS = {
    "sof-soundwire": (
        "cfg-amp:2 mic:dmic cfg-mics:4 iec61937-pcm:7,6,5 hs:rt721 spk:rt721+rt1320",     # Lenovo Yoga Pro 7 15IPH11
        "cfg-amp:2 iec61937-pcm:7,6,5 spk:rt1320 hs:rt713-sdca mic:rt713",                # MSI Prestige 16 AI+ C3MTG
        "cfg-amp:2 hs:cs42l43 spk:cs42l43-spk+cs35l56 mic:cs42l43-dmic", "cfg-amp:2 hs:cs42l43 spk:cs35l56-bridge mic:cs42l43-dmic",
        "cfg-amp:2 hs:cs42l45 spk:cs35l56 mic:cs42l45-dmic", "cfg-amp:2 hs:rt712-sdca spk:rt712 mic:rt712-dmic",
        "cfg-amp:1 hs:rt712 spk:rt712+rt1320 mic:rt712-dmic", "cfg-amp:2 hs:rt711-sdca spk:rt1316 mic:rt715-sdca",
        "cfg-amp:2 hs:rt711 spk:rt1308 mic:dmic cfg-mics:2"),
    "amd-soundwire": (
        "cfg-amp:4 spk:tas2783 hs:rt712 mic:rt712",                                       # HP ZBook Ultra G3a
        "cfg-amp:2 hs:rt721 spk:rt721 mic:acp-dmic cfg-mics:2", "cfg-amp:2 hs:rt722 spk:rt722 mic:rt722"),
}


def look():
    """In a program of its own: name the devices of the pretended card."""
    alsa, use, found = ctypes.CDLL("libasound.so.2"), ctypes.c_void_p(), ctypes.POINTER(ctypes.c_char_p)()
    if alsa.snd_use_case_mgr_open(ctypes.byref(use), b"hw:0") < 0:
        sys.exit("The sound library refused the profile.")
    count = alsa.snd_use_case_get_list(use, b"_devices/HiFi", ctypes.byref(found))
    print(*sorted(found[n].decode() for n in range(0, count, 2)))


@unittest.skipUnless(shutil.which("gcc") and DEBIAN.is_dir(), "needs gcc and alsa-ucm-conf")
class Profiles(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.top = pathlib.Path(folder.name)
        subprocess.run(["gcc", "-shared", "-fPIC", "-o", self.top / "card.so", HERE / "pretend_card.c"], check=True)
        shutil.copytree(DEBIAN, self.top / "ucm2", symlinks=True)
        shutil.copytree(OURS, self.top / "ucm2/valcon-soundwire", dirs_exist_ok=True)
        for driver in CARDS:     # as /usr/lib/valcon/sound-profiles does
            link = self.top / f"ucm2/conf.d/{driver}/{driver}.conf"
            link.unlink()
            link.symlink_to("../../valcon-soundwire/sof-soundwire.conf")
        board = self.top / "sys/devices/virtual/dmi/id"
        board.mkdir(parents=True)
        for name in ("board_vendor", "board_name", "sys_vendor", "product_name", "product_version", "product_sku", "product_family"):
            (board / name).write_text("Pretended\n")
        (self.top / "sys/class/dmi").mkdir(parents=True)
        (self.top / "sys/class/dmi/id").symlink_to("../../devices/virtual/dmi/id")

    def test_every_card_has_speakers_and_microphones(self):
        for driver, cards in CARDS.items():
            for parts in cards:
                done = subprocess.run([sys.executable, __file__, "look"], capture_output=True, text=True, env={
                    **os.environ, "LD_PRELOAD": str(self.top / "card.so"), "CARD_DRIVER": driver, "CARD_PARTS": parts,
                    "ALSA_CONFIG_UCM2": str(self.top / "ucm2"), "SYSFS_PATH": str(self.top / "sys")})
                with self.subTest(parts):
                    self.assertEqual(done.stdout.strip(), "Headphones Headset Mic Speaker", done.stderr)


if __name__ == "__main__":
    look() if sys.argv[1:] == ["look"] else unittest.main()
