#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU and check what the user can change about its look.

Changes the terminal, the wallpaper and the accent color with their commands, looks at the real
display, presses the shortcuts and moves the pointer to the bar. Results go to
tests/results/customize/.
"""
import argparse, json, pathlib, time

from desktop_test import KVM, TOP, VERSION, VM, HERE
from inspector_test import SESSION, SLOW


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results/customize")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    checks = []

    def check(name, ok, detail=""):
        checks.append({"check": name, "passed": bool(ok), "detail": detail})
        print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)

    vm = VM(a.iso, a.results, None)

    def color(x, y):
        """The color of one pixel on the display, as #RRGGBB."""
        return "#" + bytes(vm.rows(top=0)[y][3 * x:3 * x + 3]).hex().upper()

    def pointer(x, y):
        """Put the pointer somewhere at once. The virtual tablet reports places, like VMware's pointer."""
        vm.qmp("input-send-event", events=[
            {"type": "abs", "data": {"axis": axis, "value": round(at * 32767 / size)}}
            for axis, at, size in (("x", x, 1919), ("y", y, 1079))])

    def page(name, screenshot):
        """Open a page of Valcon Customize."""
        vm.run(f"pkill -f valcon-customize; (kstart -- valcon-customize {name} >/dev/null 2>&1 &)")
        time.sleep(8 * SLOW)
        vm.settle(20 * SLOW)
        vm.screenshot(screenshot)
        return vm.run(f"pgrep -f 'valcon-customize {name}'")[0] == 0

    def open_terminal(name):
        vm.run("pkill -x konsole; sleep 2")
        vm.key("meta_l", "ret")
        vm.wait("qdbus6 | grep -q org.kde.konsole", 30 * SLOW)
        time.sleep(3 * SLOW)
        vm.settle(10 * SLOW)
        vm.screenshot(name)

    def konsole(what):
        return vm.run(f"s=$(qdbus6 | grep -o 'org.kde.konsole-[0-9]*' | tail -1); qdbus6 $s {what}")[1]

    try:
        for _ in range(5 if KVM else 16):
            time.sleep(1)
            vm.key("up")   # any key stops the countdown, once the menu is there
        for k in ("home", "down", "down", "ret"):
            vm.key(k)
            time.sleep(0.5)
        vm.expect(r"valcon login:", 200 * SLOW)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"[Pp]assword:", 60 * SLOW)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"\$ ", 60 * SLOW)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        vm.wait("pgrep -x plasmashell && ! pgrep -x ksplashqml", 300 * SLOW)
        time.sleep(10 * SLOW)
        vm.run(SESSION)

        # The bar. All of its height is compared, so that a notification does not count.
        pointer(960, 500)
        time.sleep(3 * SLOW)
        vm.settle(20 * SLOW)
        vm.screenshot("1-desktop")
        rest = vm.rows(top=0, bottom=30)

        def bar(shown, seconds):
            """Wait until the bar is there, or gone."""
            end = time.time() + seconds
            while (sum(x != y for x, y in zip(rest, vm.rows(top=0, bottom=30))) > 25) != shown:
                if time.time() > end:
                    return False
                time.sleep(.5)
            return True

        hiding = vm.run("valcon-desktop bar-hiding")[1]
        pointer(960, 0)
        shown = bar(True, 5 * SLOW)
        vm.screenshot("2-bar")
        pointer(960, 500)
        check("The bar shows when the pointer touches the edge, and hides again",
              hiding == "autohide" and shown and bar(False, 5 * SLOW), hiding)
        quick = []
        for _ in range(3):
            pointer(960, 0)
            pointer(960, 500)
            time.sleep(2 * SLOW)
            quick.append(bar(False, 5 * SLOW))
        check("It also hides after a very quick touch", all(quick), str(quick))

        # The terminal.
        rc, out = vm.run("valcon-terminal | grep -c font-size; valcon-terminal | grep -c '^\\* [a-z]'")
        check("Terminal: lists its settings, none changed at first", out.split() == ["1", "0"], out.replace("\n", " "))
        open_terminal("3-terminal")
        vm.key("ctrl", "shift", "ret")
        time.sleep(4 * SLOW)
        vm.key("ctrl", "shift", "ret")
        time.sleep(4 * SLOW)
        views = konsole("/Windows/1 viewHierarchy")   # [side by side], {one above the other}, one line for each tab
        vm.screenshot("4-splits")
        check("Ctrl+Shift+Enter splits the terminal, each time in the direction that fits",
              konsole("/Windows/1 sessionCount") == "3" and "[" in views and "{" in views, views)
        vm.key("ctrl", "shift", "w")
        time.sleep(4 * SLOW)
        vm.key("ctrl", "shift", "t")
        time.sleep(4 * SLOW)
        views = konsole("/Windows/1 viewHierarchy")
        check("Konsole's own shortcuts still work beside it",
              konsole("/Windows/1 sessionCount") == "3" and len(views.splitlines()) == 2, views.replace("\n", " "))

        # A change must reach the terminal that is already open.
        open_terminal("5-terminal-again")
        rc, out = vm.run("valcon-terminal background '#123456' && valcon-terminal opacity 100 && valcon-terminal cursor bar")
        vm.settle(10 * SLOW)
        seen = color(960, 640)
        check("An open terminal changes color right away", rc == 0 and seen == "#123456", f"{out} {seen}")
        vm.screenshot("6-changed-while-open")

        rc, out = vm.run("for s in 'colors ValconForest' 'font Hack' 'font-size 16' 'prompt two-line' 'greeting off'"
                         " 'tab-bar always' 'tab-position bottom' 'accent #FF66CC'; do valcon-terminal $s || exit 1; done;"
                         " valcon-terminal keys new-tab Ctrl+T; valcon-terminal | grep -c '^\\* [a-z]'")
        check("Terminal settings are saved", rc == 0 and out.split()[-1:] == ["11"], out)
        open_terminal("7-terminal-customized")
        font = vm.run("kreadconfig6 --file ~/.local/share/konsole/ValconCustom.profile --group Appearance --key Font; fc-match Hack family")[1]
        check("A new terminal uses the chosen font", font.startswith("Hack,16") and font.endswith("Hack"), font)
        before = konsole("/Windows/1 sessionCount")
        vm.key("ctrl", "t")
        time.sleep(4 * SLOW)
        after = konsole("/Windows/1 sessionCount")
        vm.key("ctrl", "shift", "ret")
        time.sleep(4 * SLOW)
        split = konsole("/Windows/1 sessionCount")
        check("A changed terminal shortcut works, and the others stay", (before, after, split) == ("1", "2", "3"),
              f"{before} tab, then {after}, then a split")
        vm.screenshot("8-tabs-and-split")

        vm.run("valcon-desktop theme light")
        vm.settle(20 * SLOW)
        rc, out = vm.run("valcon-terminal | grep -E '^\\S? *(colors|font) '; grep Parent ~/.local/share/konsole/ValconCustom.profile")
        check("A new desktop theme keeps the user's terminal", "ValconForest" in out and "Hack" in out and "ValconLight" in out,
              " ".join(out.split()[:12]))
        rc, out = vm.run("valcon-terminal colors nothing; valcon-terminal opacity 5; valcon-terminal font-size abc;"
                         " valcon-terminal keys copy Ctrl+T; valcon-terminal keys copy Ctrl+Shift+N")
        check("Values that make no sense are refused", rc != 0 and len(out.splitlines()) == 5, out.replace("\n", "; "))
        vm.run("pkill -x konsole")
        check("The Terminal page opens", page("terminal", "9-terminal-page"))
        vm.run("valcon-terminal reset; valcon-desktop theme dark")
        rc, out = vm.run("ls ~/.local/share/konsole/*.profile ~/.local/share/konsole/*.colorscheme 2>/dev/null;"
                         " kreadconfig6 --file konsolerc --group 'Desktop Entry' --key DefaultProfile;"
                         " kreadconfig6 --file konsolerc --group TabBar --key TabBarVisibility;"
                         " valcon-terminal | grep '^\\* [a-z]'")
        check("Terminal reset leaves nothing behind", out == "ValconDark.profile", out)

        # Wallpapers and the accent color.
        vm.run("pkill -f valcon-customize; loginctl unlock-session")
        rc, out = vm.run("valcon-desktop wallpaper | wc -l; valcon-desktop wallpaper current")
        check("Lists 15 wallpapers beside the theme's", out.split() == ["16", "theme"], out.replace("\n", " "))
        for name in ("radar", "paper"):
            before = vm.rows()
            vm.run(f"valcon-desktop wallpaper {name}")
            changed = vm.wait_for_change(before, 30 * SLOW)
            vm.settle(20 * SLOW)
            vm.screenshot(f"10-wallpaper-{name}")
            check(f"Wallpaper {name} shows", changed)
        rc, out = vm.run("python3 -c \"from PySide6.QtGui import QImage; i = QImage(1600, 900, QImage.Format.Format_RGB32);"
                         " i.fill(0x2266AA); i.save('/home/valcon/My \\$(id) photo & co.png')\";"
                         " valcon-desktop wallpaper ~/My*photo*; valcon-desktop wallpaper current; rm ~/My*photo*")
        vm.settle(20 * SLOW)
        seen = color(100, 700)
        check("An own picture shows, also after the original is gone", rc == 0 and seen == "#2266AA", f"{out} {seen}")
        vm.run("valcon-desktop theme arctic")
        time.sleep(3 * SLOW)
        vm.settle(20 * SLOW)
        seen = color(100, 700)
        check("It stays when the theme changes", seen == "#2266AA", seen)
        rc, out = vm.run("echo no > ~/no.png; valcon-desktop wallpaper ~/no.png; valcon-desktop wallpaper nothing; valcon-desktop accent red")
        check("What is no picture or color is refused", rc != 0 and len(out.splitlines()) >= 3, out.replace("\n", "; "))
        vm.run("loginctl lock-session")
        time.sleep(5 * SLOW)
        vm.settle(20 * SLOW)
        vm.screenshot("11-lock-screen")
        seen = color(100, 700)
        check("The lock screen shows the own picture too", abs(int(seen[5:], 16) - 0xAA) < 60 and int(seen[5:], 16) > int(seen[1:3], 16) + 40, seen)
        vm.run("loginctl unlock-session")
        time.sleep(3 * SLOW)
        check("The Wallpapers page opens", page("wallpapers", "12-wallpapers-page"))
        vm.run("valcon-desktop theme dark; valcon-desktop accent '#22CC88'")
        vm.settle(20 * SLOW)
        vm.screenshot("13-accent")
        found = sum(row.count(bytes.fromhex("1B9366")) for row in vm.rows())   # a selected row, in KDE's shade of it
        check("An open window follows the accent color", found > 2000, f"{found} pixels")
        vm.run("valcon-desktop reset; pkill -f valcon-customize")
        rc, out = vm.run("valcon-desktop wallpaper current; valcon-desktop accent; valcon-desktop bar-hiding; ls ~/.local/share/wallpapers | wc -l")
        check("Reset goes back to the theme and keeps the own picture", out.split() == ["theme", "theme", "autohide", "1"], out.replace("\n", " "))

        # The desktop shortcuts that desktop_test.py does not press.
        def press(name, keys, command, screenshot=None):
            vm.key(*keys)
            rc, out = vm.wait(command, 20 * SLOW)
            if screenshot:
                vm.settle(20 * SLOW)
                vm.screenshot(screenshot)
            check(name, rc == 0, out[:200])

        rc, out = vm.run("valcon-desktop shortcuts | grep -c Meta; valcon-desktop shortcuts | grep 'Not set'")
        check("Every shortcut in the list has a key", rc == 1 and int(out) > 35, out)
        press("Meta+/ shows all shortcuts", ("meta_l", "slash"), "pgrep -f 'valcon-customize shortcuts'", "14-shortcuts")
        press("Meta+W shows all windows", ("meta_l", "w"), "qdbus6 org.kde.KWin /Effects activeEffects | grep overview", "15-overview")
        vm.key("esc")
        time.sleep(2 * SLOW)
        press("Meta+Esc opens the system monitor", ("meta_l", "esc"), "pgrep -f plasma-systemmonitor")
        press("Meta+E opens the files", ("meta_l", "e"), "pgrep -x dolphin")
        press("Meta+I opens the Inspector", ("meta_l", "i"), "pgrep -f valcon-inspector")
        press("Meta+S takes a screenshot of an area", ("meta_l", "s"), "pgrep -x spectacle", "16-area")
        vm.key("esc")
        time.sleep(2 * SLOW)
        vm.run("pkill spectacle; pkill dolphin; pkill -f valcon-inspector; pkill -f plasma-systemmonitor; pkill -f valcon-customize")
        vm.settle(20 * SLOW)
        before = vm.rows()
        vm.key("meta_l", "v")
        check("Meta+V shows what was copied", vm.wait_for_change(before, 20 * SLOW))
        vm.key("esc")
        vm.serial.sendall(b"sudo systemctl poweroff\n")
        vm.proc.wait(90 * SLOW)
    finally:
        vm.proc.kill()
        good = sum(c["passed"] for c in checks)
        (a.results / "results.json").write_text(json.dumps({"image": a.iso.name, "checks": checks}, indent=2) + "\n")
        print(f"{good} of {len(checks)} checks passed")
    raise SystemExit(good != len(checks))


if __name__ == "__main__":
    main()
