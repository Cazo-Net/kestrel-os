#!/usr/bin/env python3
"""Tests of the store's list of apps, its safety checks and what it says about access: python3 test_store.py

Needs python3-yaml. It uses made-up lists and neither installs anything nor goes online.
"""
import gzip
import json
import os
import pathlib
import sys
import tempfile
import types
import unittest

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

from valcon_store import catalog, debian, flathub, ratings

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
        self.assertTrue(flathub.REF.fullmatch("app/org.gimp.GIMP/x86_64/stable"))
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
