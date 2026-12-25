#!/usr/bin/env python3
"""Tests of the store's list of apps, its safety checks and what it says about access: python3 test_store.py

Needs python3-yaml. It uses made-up lists and neither installs anything nor goes online.
"""
import configparser
import gzip
import json
import os
import pathlib
import sys
import tempfile
import time
import types
import unittest
from xml.etree import ElementTree

LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))
home = tempfile.TemporaryDirectory()
os.environ["HOME"] = home.name
os.environ.pop("XDG_CACHE_HOME", None)
os.environ.pop("XDG_DATA_HOME", None)

try:
    import gi  # noqa: F401
except ImportError:  # the parts tested here don't use flatpak's library itself
    gi = types.ModuleType("gi")
    gi.require_version = lambda *_: None
    gi.repository = types.ModuleType("gi.repository")
    for n in ("Flatpak", "Gio", "GLib"):
        setattr(gi.repository, n, types.SimpleNamespace())
    sys.modules.update({"gi": gi, "gi.repository": gi.repository})

from valcon_store import catalog, debian, flathub, ratings, windows

ENTRY = (LIB if LIB.is_dir() else pathlib.Path("/usr/lib/valcon-apps")).parents[1] / "share/applications/valcon-store.desktop"
INCLUDES = ENTRY.parents[3]

DEBIAN = """---
File: DEP-11
Origin: debian-trixie-main
---
Type: desktop-application
ID: org.gimp.GIMP
Package: gimp
Name: {C: GIMP, de: GIMP}
Summary: {C: Create images and edit photographs}
Description: {C: "<p>Edit <em>photos</em>.</p><ul><li>Layers</li></ul>"}
Keywords: {C: [Photoshop, painting]}
Categories: [Graphics]
Icon: {cached: [{name: gimp_gimp.png, width: 48, height: 48}, {name: gimp_gimp.png, width: 64, height: 64}]}
Launchable: {desktop-id: [gimp.desktop]}
Screenshots:
- thumbnails: [{url: g/1.png, width: 752, height: 423}, {url: g/2.png, width: 224, height: 126}]
ProjectLicense: GPL-3.0+
---
Type: desktop-application
ID: evil.desktop
Package: "-o=Dir::Etc=x evil"
Name: {C: Evil}
Summary: {C: Name that apt would read as an option}
---
Type: desktop-application
ID: org.gimp.Second
Package: gimp
Name: {C: Second app in the same package}
Summary: {C: x}
---
Type: font
ID: a.font
Package: fonts-x
Name: {C: A font}
"""
FLATHUB = """<?xml version="1.0"?><components>
<component type="desktop-application"><id>org.gimp.GIMP</id><name>GNU Image Manipulation Program</name><name xml:lang="de">Anders</name>
<summary>Images</summary><bundle type="flatpak">app/org.gimp.GIMP/x86_64/stable</bundle><project_license>GPL-3.0+</project_license>
<screenshots><screenshot><image type="source" width="1920" height="1080">https://dl.flathub.org/media/o.png</image>
<image type="thumbnail" width="1248" height="702">https://dl.flathub.org/media/a.png</image></screenshot>
<screenshot><image type="thumbnail" width="752" height="423">https://dl.flathub.org/media/b.png</image></screenshot>
<screenshot><image type="thumbnail" width="752" height="423">http://plain.example/c.png</image></screenshot></screenshots>
<custom><value key="flathub::verification::verified">true</value></custom></component>
<component type="desktop"><id>com.spotify.Client.desktop</id><name>Spotify</name><summary>Müsic streaming</summary>
<bundle type="flatpak">app/com.spotify.Client/x86_64/stable</bundle><project_license>LicenseRef-proprietary=https://x</project_license>
<categories><category>Audio</category></categories></component>
<component type="runtime"><id>org.kde.Platform</id><name>Runtime</name><bundle type="flatpak">runtime/org.kde.Platform/x86_64/6.9</bundle></component>
</components>"""


class TestCatalog(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        d = pathlib.Path(home.name)
        (d / "c.yml").write_text(DEBIAN)
        catalog.SHIPPED = d / "shipped.db"
        cls.shipped = catalog.build(catalog.SHIPPED, catalog.debian([d / "c.yml"], "/icons"))
        listed = catalog.FLATPAK / "appstream/flathub/x86_64/active/appstream.xml.gz"
        listed.parent.mkdir(parents=True)
        listed.write_bytes(gzip.compress(FLATHUB.encode()))

    def test_1_debian_only(self):
        self.assertEqual(self.shipped, 2)  # not the font, and not the package with a hostile name
        c = catalog.Catalog()
        self.assertEqual(c.path, catalog.SHIPPED)
        gimp = c.search("gim")[0]
        for a in c.rows("SELECT id FROM app"):
            self.assertEqual([o["ref"] for o in c.offers(a["id"])], ["gimp"])  # both can be installed
        self.assertEqual(gimp["about"], "Edit photos.\n\n• Layers")
        self.assertEqual(gimp["icon"], "/icons/gimp_gimp.png")
        self.assertEqual(gimp["launch"], "gimp.desktop")
        self.assertEqual(json.loads(gimp["shots"]), [["https://appstream.debian.org/media/trixie/g/1.png", 752, 423]])

    def test_newer_pictures(self):
        d = pathlib.Path(home.name)
        (d / "new.yml").write_text(DEBIAN.replace("g/1.png", "h/1.png").replace("Package: gimp", "Package: other").replace("{C: GIMP,", "{C: Fake,"))
        new = next(catalog.debian([d / "c.yml"], pictures=d / "new.yml"))
        self.assertIn("trixie/h/1.png", new["shots"])
        self.assertEqual((new["ref"], new["name"]), ("gimp", "GIMP"))  # nothing else comes from the newer list
        self.assertEqual(next(catalog.debian([d / "c.yml"], pictures=d / "missing.yml"))["shots"], "")

    def test_2_both(self):
        self.assertTrue(catalog.refresh())
        self.assertFalse(catalog.refresh())  # nothing newer
        c = catalog.Catalog()
        self.assertEqual(c.count(), 3)
        gimp = c.search("photoshop")[0]
        self.assertEqual([(o["source"], o["verified"]) for o in c.offers(gimp["id"])], [("debian", None), ("flathub", 1)])
        self.assertEqual([s[0][-5:] for s in json.loads(gimp["shots"])], ["a.png", "b.png"])
        self.assertEqual(catalog.best(c.offers(gimp["id"]), "Graphics")["source"], "flathub")
        self.assertEqual(catalog.best(c.offers(gimp["id"]), "Network Security")["source"], "debian")
        both = [{"source": "debian", "ref": "piper", "verified": None}, {"source": "flathub", "ref": "app/org.freedesktop.Piper/x86_64/stable", "verified": 1}]
        self.assertEqual(catalog.best(both, "Settings")["source"], "debian")
        spotify = c.search("MUSIC")[0]
        o = c.offers(spotify["id"])[0]
        self.assertEqual((spotify["name"], o["verified"], o["free"]), ("Spotify", 0, 0))
        self.assertEqual([a["name"] for a in c.group("Music and video")], ["Spotify"])
        self.assertEqual(c.by_ref("debian", "gimp")["id"], gimp["id"])
        self.assertEqual([a["id"] for a in c.by_keys(["nothing", "org.gimp.gimp"])], [gimp["id"]])

    def test_3_odd_searches(self):
        c = catalog.Catalog()
        for text in ('"', "' OR 1", "a* NEAR(b)", "-", "", "NOT", "name:x", "%_"):
            c.search(text)

    def test_4_damaged(self):
        path = catalog.CACHE / "catalog.db"
        path.write_bytes(b"not a database")
        self.assertEqual(catalog.Catalog().path, catalog.SHIPPED)
        self.assertTrue(catalog.refresh())
        self.assertEqual(catalog.Catalog().count(), 3)
        self.assertEqual(sorted(p.name for p in catalog.CACHE.iterdir()), ["catalog.db", "lock"])

    def test_instead(self):
        known = catalog.picks()["instead"]
        find = lambda text: (catalog.instead_of(text, known) or {}).get("title")
        self.assertEqual(find("Photoshop"), "Adobe Photoshop")
        self.assertEqual(find("adobe photoshop cc"), "Adobe Photoshop")
        self.assertEqual(find("photosh"), "Adobe Photoshop")
        self.assertEqual(find("notepad++"), "Notepad++")
        for text in ("pho", "gimp", "photo", "word", "", "firefox"):
            self.assertIn(find(text), (None, "Adobe Photoshop") if text == "photo" else (None,), text)


class TestWindows(unittest.TestCase):
    """Real names of installers, so that a change to the rules can't silently lose one."""
    APPS = [(n.lower(), n) for n in ("Firefox", "OBS Studio", "KeePassXC", "VLC", "Prism Launcher", "Prism", "1Password", "Notion", "Discord", "Krita", "Invoice Ninja")]

    def match(self, path):
        return windows.match(path, self.APPS, catalog.picks())

    def test_names(self):
        for file, name in {"Firefox Setup 146.0.exe": "Firefox", "OBS-Studio-31.0.3-Windows-Installer.exe": "OBS Studio", "KeePassXC-2.7.9-Win64.msi": "KeePassXC",
                           "vlc-3.0.21-win64 (1).exe": "VLC", "PrismLauncher-Windows-MSVC-Setup-9.1.exe": "Prism Launcher", "1PasswordSetup-latest.exe": "1Password",
                           "DiscordSetup.exe": "Discord", "krita-x64-5.2.6-setup.exe": "Krita"}.items():
            self.assertEqual(self.match("/x/" + file)[:2], ("same", name), file)
        self.assertEqual(self.match("/x/Discord Bot Maker.exe")[0], "like")
        self.assertEqual(self.match("/x/invoice.exe"), ("like", "invoice", ["invoice ninja"]))
        for file in ("setup.exe", "installer.exe", ".exe", "", "x.exe", "LINE Setup.exe", "a" * 250 + ".exe", "\udcff<b>.exe"):
            self.assertEqual(self.match("/x/" + file)[0], "", file)

    def test_known(self):
        for file, title in {"npp.8.7.Installer.x64.exe": "Notepad++", "7z2409-x64.exe": "The 7-Zip window", "iTunes64Setup.exe": "iTunes", "ccsetup631.exe": "CCleaner",
                            "winamp592_10042_final_full_en-us.exe": "This player", "CrystalDiskInfo9_5_0.exe": "CrystalDiskInfo", "Install VALORANT.exe": "VALORANT",
                            "566.36-desktop-win10-win11-64bit-international-dch-whql.exe": "The NVIDIA program for Windows"}.items():
            kind, name, entry = self.match("/x/" + file)
            self.assertEqual((kind, name), ("known", title), file)
            self.assertTrue(entry["use"] or entry["why"])
        self.assertEqual(self.match("/x/ChromeSetup.exe")[2], ["com.google.chrome"])
        self.assertEqual(self.match("/x/tsetup-x64.5.9.0.exe")[2], ["org.telegram"])

    def test_product_name(self):
        """The name inside the file counts more than the file's own, and files that aren't programs are left alone."""
        field = lambda text: "ProductName\0\0".encode("utf-16-le") + text.encode("utf-16-le") + b"\0\0"
        base = pathlib.Path(tempfile.mkdtemp())
        for name, data, says in (("a.exe", b"MZ" + bytes(900) + field("OBS Studio") + bytes(50), "OBS Studio"), ("b.exe", b"MZ" + bytes(901) + field("Krita"), "Krita"),
                                 ("c.exe", field("Krita"), ""), ("d.exe", b"MZ" + field(""), ""), ("e.exe", b"MZ" + "ProductName\0".encode("utf-16-le"), ""), ("f.exe", b"", "")):
            (base / name).write_bytes(data)
            self.assertEqual(windows.product(base / name), says, name)
        self.assertEqual(self.match(base / "a.exe")[:2], ("same", "OBS Studio"))
        os.mkfifo(base / "pipe.exe")
        for name in ("pipe.exe", "missing.exe", "."):
            self.assertEqual(windows.product(base / name), "")
        (base / "big.exe").write_bytes(b"MZ" + "ProductName\0".encode("utf-16-le") * 250_000)
        start = time.monotonic()
        windows.product(base / "big.exe")
        self.assertLess(time.monotonic() - start, 2)

    def test_picks(self):
        """No name stands in two entries, and every entry has something to say."""
        picks, seen = catalog.picks(), {}
        for e in picks["instead"] + picks["aka"]:
            self.assertTrue(e.get("use") or e.get("why"), e)
            for n in e["names"]:
                self.assertIs(seen.get(windows.flat(n), e), e, n)
                seen[windows.flat(n)] = e
        # The store's menu entry names the same kinds of files, or a double-click would not come here.
        entry = next(line for line in ENTRY.read_text().splitlines() if line.startswith("MimeType="))
        kinds = [t for e in picks["opens"] for t in e["types"]]
        self.assertEqual(entry.rstrip(";").split(";")[-len(kinds):], kinds)
        self.assertTrue(all(e["use"] for e in picks["opens"]))
        # KDE doesn't put an app before the store by itself: without a line here it is one or the other, by chance.
        defaults = configparser.ConfigParser(delimiters="=", interpolation=None)
        defaults.optionxform = str
        defaults.read(INCLUDES / "etc/xdg/mimeapps.list")
        other = {a.get("type"): kind.get("type") for kind in ElementTree.parse(INCLUDES / "usr/share/mime/packages/valcon-office.xml").getroot()
                 for a in kind.findall("{*}alias")}
        for e in picks["opens"]:
            for t in e["types"]:
                self.assertTrue(t == t.lower() or other.get(t) == t.lower(), f"KDE finds no app for {t}")
                first = defaults["Default Applications"].get(t.lower(), "").lower()
                self.assertNotIn("valcon-store", first)
                self.assertTrue(all(app in first for app in e["use"][:1]), t)
        for e in picks["instead"]:
            self.assertIn("title", e)
            self.assertIn(e.get("own"), (None, *(o["key"] for o in picks["own"])))


class TestDebian(unittest.TestCase):
    def test_names(self):
        for name in ("gimp", "g++", "libstdc++6", "0ad", "python3.13"):
            self.assertTrue(debian.NAME.fullmatch(name), name)
        for name in ("", "-y", "gimp-", "gimp=1", "gimp/sid", "a b", "Gimp", "./x.deb", "/tmp/x.deb", "x;id", "x*", "gimp\n", "gimp:i386"):
            self.assertFalse(debian.NAME.fullmatch(name), name)

    def test_plans(self):
        mine = {"plasma-desktop", "dolphin", "kinfocenter"}
        ok = lambda *a: debian.check(*a, mine)
        ok("install", "gimp", 0, {"gimp", "libgimp"}, set())
        ok("install", "gimp", 0, set(), set())  # already there
        ok("remove", "dolphin", 0, set(), {"dolphin"})
        ok("remove", "gimp", 0, set(), {"gimp", "gimp-extra"})
        for plan in (("install", "x", 100, set(), set()), ("install", "gimp", 0, {"gimp"}, {"plasma-desktop"}), ("install", "g.mp", 0, {"gimp"}, set()),
                     ("remove", "dolphin", 0, set(), {"dolphin", "plasma-desktop"}), ("remove", "a", 0, {"b"}, {"a"})):
            with self.assertRaises(debian.Refused, msg=plan):
                ok(*plan)


class TestFlathub(unittest.TestCase):
    def test_refs(self):
        for ref in ("app/org.gimp.GIMP/x86_64/stable", "runtime/org.freedesktop.Platform.VulkanLayer.MangoHud/x86_64/26.08"):
            self.assertTrue(flathub.REF.fullmatch(ref), ref)
        for ref in ("app/../x", "runtime/org.kde.Platform/x86_64/6.9", "--x", "app/a.b/x86_64/stable\n", "app/a.b/aarch64/stable", "app/a.b/x86_64/../../x"):
            self.assertFalse(flathub.REF.fullmatch(ref), ref)

    def test_ratings(self):
        stars = lambda *n: {"star0": 0, **{f"star{i}": c for i, c in enumerate(n, 1)}, "total": sum(n)}
        self.assertEqual(ratings.means({"org.videolan.VLC": stars(1, 0, 0, 0, 9), "org.videolan.vlc.desktop": stars(12, 0, 0, 0, 0), "a.Few": stars(0, 0, 0, 0, 9),
                                        "a.Bad": {"star1": "99"}, "a.Less": stars(-5, 0, 0, 0, 99), "a.List": []}), {"org.videolan.vlc": [1.0, 12]})
        for damaged in ([], None, "x"):
            self.assertEqual(ratings.means(damaged), {})
        self.assertEqual(ratings.read(), {})

    def test_permissions(self):
        say = lambda text: {words: broad for broad, words in flathub.permissions(text)}
        self.assertEqual(say("[Application]\nname=x\n"), {"Has no special access": False})
        self.assertEqual(say("[Context]\nshared=network;ipc;\nfilesystems=xdg-music:ro;!home;xdg-run/pipewire-0;\n"),
                         {"Can use some of your folders: music": False, "Can use the network": False})
        broad = say("[Context]\nsockets=x11;\ndevices=all;\nfilesystems=host;\n[Session Bus Policy]\norg.freedesktop.Flatpak=talk\n")
        self.assertEqual(set(broad.values()), {True})
        self.assertEqual(len(broad), 4)
        self.assertIn("Can read all your files", say("[Context]\nfilesystems=host:ro;\n"))


if __name__ == "__main__":
    unittest.main()
