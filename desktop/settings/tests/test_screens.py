#!/usr/bin/env python3
"""Several screens keep their places when one of them changes. Needs Valcon's files where the image has them."""
import pathlib
import re
import sys
import tempfile
import unittest

sys.path[:0] = ["/usr/lib/valcon-settings", "/usr/lib/valcon"]
sys.dont_write_bytecode = True

from pages import display


def screen(name, x, y, wide, high, scale=1, priority=1, enabled=True, rotation=1):
    modes = [{"id": "1", "size": {"width": wide, "height": high}, "refreshRate": 60}, {"id": "2", "size": {"width": 1280, "height": 720}, "refreshRate": 60}]
    return {"name": name, "enabled": enabled, "modes": modes, "currentModeId": "1", "pos": {"x": x, "y": y}, "scale": scale, "preferredModes": ["1"],
            "priority": priority, "rotation": rotation}


class Screens(unittest.TestCase):
    laptop = screen("eDP-1", 0, 0, 1920, 1080)
    beside = screen("DP-1", 1920, 0, 2560, 1440, priority=2)
    above = screen("DP-1", 0, 0, 2560, 1440, priority=2)
    below = screen("eDP-1", 320, 1440, 1920, 1080)

    def test_the_next_screen_follows(self):
        both = [self.laptop, self.beside]
        self.assertEqual(display.side_by_side(both, "eDP-1", {"scale": 1.5}), ["output.DP-1.position.1280,0"])
        self.assertEqual(display.side_by_side(both, "eDP-1", {"rotation": 2}), ["output.DP-1.position.1080,0"])
        self.assertEqual(display.side_by_side(both, "eDP-1", {"currentModeId": "2"}), ["output.DP-1.position.1280,0"])
        self.assertEqual(display.side_by_side([self.above, self.below], "DP-1", {"scale": 2}), ["output.eDP-1.position.320,720"])

    def test_no_screen_loses_touch(self):
        large = screen("DP-1", 0, 0, 2560, 1440)
        low = screen("eDP-1", 2560, 840, 1920, 600, priority=2)
        self.assertEqual(display.side_by_side([large, low], "DP-1", {"currentModeId": "2"}), ["output.eDP-1.position.1280,120"])
        left = [screen("eDP-1", 0, 840, 1920, 600), screen("DP-1", 1920, 0, 2560, 1440, priority=2)]
        self.assertEqual(display.side_by_side(left, "DP-1", {"scale": 2}), ["output.eDP-1.position.0,120"])
        under = [screen("DP-1", 0, 0, 2560, 1440), screen("eDP-1", 1600, 1440, 960, 600, priority=2)]
        self.assertEqual(display.side_by_side(under, "DP-1", {"scale": 2}), ["output.eDP-1.position.320,720"])

    def test_three_screens(self):
        large = screen("DP-1", 0, 0, 2560, 1440)
        stacked = [large, screen("A", 2560, 0, 1280, 720), screen("B", 2560, 720, 1280, 720)]        # B still touches A
        self.assertEqual(display.side_by_side(stacked, "DP-1", {"scale": 2}), ["output.A.position.1280,0", "output.B.position.1280,720"])
        row = [large, screen("A", 2560, 840, 1280, 600), screen("B", 3840, 1200, 1280, 600)]        # B goes with A
        self.assertEqual(display.side_by_side(row, "DP-1", {"scale": 2}), ["output.A.position.1280,120", "output.B.position.2560,480"])
        middle = [screen("A", 0, 0, 1280, 720), screen("DP-1", 1280, 0, 2560, 1440), screen("B", 3840, 840, 1280, 600)]
        self.assertEqual(display.side_by_side(middle, "DP-1", {"enabled": False}), ["output.B.position.1280,120"])

    def test_the_desktop_starts_at_zero(self):
        row = [screen("A", 0, 0, 1280, 600), screen("B", 1280, 500, 1280, 600), screen("C", 2560, 0, 1280, 600)]
        moved = dict(re.findall(r"output\.(\w+)\.position\.(-?\d+,-?\d+)", " ".join(display.side_by_side(row, "B", {"enabled": False}))))
        self.assertEqual(moved, {"C": "1280,0"})
        wall = [screen("DP-1", 0, 0, 2560, 1440), screen("A", 2560, 1000, 1280, 720), screen("B", 3840, 0, 1280, 1080)]
        places = [int(n) for move in display.side_by_side(wall, "DP-1", {"scale": 2}) for n in move.rpartition(".")[2].split(",")]
        self.assertEqual(min(places), 0)

    def test_nothing_else_moves(self):
        both = [self.laptop, self.beside]
        self.assertEqual(display.side_by_side(both, "DP-1", {"scale": 2}), [])
        self.assertEqual(display.side_by_side(both, "eDP-1", {}), [])       # the refresh rate alone
        mirrored = screen("DP-1", 0, 0, 1920, 1080, priority=2)
        self.assertEqual(display.side_by_side([self.laptop, mirrored], "eDP-1", {"scale": 1.5}), [])
        self.assertEqual(display.side_by_side([self.laptop], "eDP-1", {"scale": 1.5}), [])

    def test_on_and_off(self):
        off = screen("DP-1", 0, 0, 2560, 1440, enabled=False, priority=0)
        off["currentModeId"] = ""
        self.assertEqual(display.side_by_side([self.laptop, off], "DP-1", {"enabled": True}), ["output.DP-1.position.1920,0"])
        self.assertEqual(display.side_by_side([self.laptop, self.beside], "eDP-1", {"enabled": False}), ["output.DP-1.position.0,0"])

    def test_going_back(self):
        off = screen("DP-1", 0, 0, 2560, 1440, enabled=False, priority=0)
        self.assertIn("output.DP-1.disable", display.as_now([self.laptop, off]))
        second = {**self.laptop, "priority": 2}
        first = {**self.beside, "priority": 1}
        self.assertEqual(display.as_now([second, first])[-2:], ["output.DP-1.priority.1", "output.eDP-1.priority.2"])
        self.assertIn("output.DP-1.position.1920,0", display.as_now([second, first]))

    @staticmethod
    def after(everything, changes):
        """The screens after these changes, as KWin would make them."""
        found = {s["name"]: dict(s) for s in everything}
        for change in changes:
            _output, name, what, *value = change.split(".", 3)
            value = value[0] if value else ""
            found[name].update({"enable": {"enabled": True}, "disable": {"enabled": False, "priority": 0}, "mode": {"currentModeId": value},
                                "scale": {"scale": value and "," not in value and float(value)}, "priority": {"priority": value.isdigit() and int(value)},
                                "position": {"pos": dict(zip("xy", map(int, value.split(",")))) if "," in value else None}}[what])
        return list(found.values())

    def test_the_same_picture(self):
        both = [self.laptop, self.beside]
        self.assertEqual(display.together(both), "extend")
        same = self.after(both, display.mirror(both))
        self.assertEqual([display.area(s) for s in same], [(0, 0, 1920, 1080)] * 2)
        self.assertEqual([s["currentModeId"] for s in same], ["1", "1"])            # each as sharp as it can be
        self.assertEqual(display.together(same), "mirror")
        back = self.after(same, display.extend(same))
        self.assertEqual([display.area(s) for s in back], [(0, 0, 1920, 1080), (1920, 0, 2560, 1440)])
        self.assertEqual([s["scale"] for s in back], [1, 1])

    def test_the_same_picture_on_a_projector_of_another_shape(self):
        laptop, projector = screen("eDP-1", 0, 0, 2560, 1600, scale=2), screen("HDMI-A-1", 1280, 0, 1024, 768, priority=2)
        same = self.after([laptop, projector], display.mirror([laptop, projector]))
        self.assertEqual([display.area(s) for s in same], [(0, 0, 1280, 720)] * 2)  # a size that both have
        back = self.after(same, display.extend(same))
        self.assertEqual([display.area(s) for s in back], [(0, 0, 1280, 800), (1280, 0, 1024, 768)])
        for one in laptop, projector:
            one["modes"] = one["modes"][:1]                                         # nothing in common
        same = self.after([laptop, projector], display.mirror([laptop, projector]))
        x, y, wide, high = display.area(same[1])
        self.assertTrue(x > 0 and y < 5 and x + wide <= 1280 and 790 < high <= 800, display.area(same[1]))
        self.assertEqual(display.together(same), "mirror")

    def test_only_one(self):
        both = [self.laptop, self.beside]
        one = self.after(both, display.only(both, "DP-1"))
        self.assertEqual(display.together(one), "DP-1")
        self.assertEqual(display.area(one[1]), (0, 0, 2560, 1440))
        again = self.after(one, display.extend(one))
        self.assertEqual([display.area(s) for s in again], [(2560, 0, 1920, 1080), (0, 0, 2560, 1440)])

    def test_each_side(self):
        for side in "right", "left", "above", "below":
            moved = self.after([self.laptop, self.beside], display.put(self.laptop, self.beside, side))
            self.assertEqual(display.place(*moved), side)
            self.assertEqual(display.together(moved), "extend")
            self.assertEqual(min(min(s["pos"].values()) for s in moved), 0)
            self.assertEqual(len(display.reachable({s["name"]: display.area(s) for s in moved})), 2)

    def test_names(self):
        with tempfile.TemporaryDirectory() as folder:
            display.DRM, before = pathlib.Path(folder), display.DRM
            self.addCleanup(setattr, display, "DRM", before)
            for name, model in ("HDMI-A-1", b"EPSON PJ\n    "), ("DP-1", b"U2415\n       "), ("DP-2", b"U2415\n       "), ("DP-3", b"\x1b<b>x\n       "):
                (display.DRM / f"card1-{name}").mkdir()
                (display.DRM / f"card1-{name}/edid").write_bytes(bytes(54) + b"\0\0\0\xfc\0" + model + bytes(60))
            self.assertEqual(display.titles(["eDP-1", "HDMI-A-1", "HDMI-A-2", "Virtual-1"]),
                             {"eDP-1": "Built-in screen", "HDMI-A-1": "EPSON PJ (HDMI)", "HDMI-A-2": "HDMI screen", "Virtual-1": "Screen Virtual-1"})
            self.assertEqual([*display.titles(["DP-1", "DP-2"]).values()], ["U2415 (DisplayPort), DP-1", "U2415 (DisplayPort), DP-2"])
            self.assertEqual(display.titles(["DP-3"])["DP-3"], "<b>x (DisplayPort)")


if __name__ == "__main__":
    unittest.main()
