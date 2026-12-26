#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU and check what the user can change about its look.

Changes the terminal, the wallpaper and the accent color with their commands, looks at the real
display, presses the shortcuts and uses the Start menu and the bar with the pointer. Results go to
tests/results/customize/. It takes about 45 minutes without KVM; --only repeats single parts,
without writing results.json.
"""
import argparse, base64, json, pathlib, re, time

from desktop_test import DESKTOP_READY, TOP, VERSION, VM, HERE
from inspector_test import SESSION, SLOW


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results/customize")
    p.add_argument("--only", nargs="+", choices=("start", "bar", "terminal", "tiling", "pictures", "shortcuts"))
    p.add_argument("--graphics", choices=("gpu", "software"), help="how the desktop draws, instead of what the login finds out")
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

    def send(kind, what, *states):
        """Press (True) and release (False) a mouse button or a key."""
        data = {"button": what} if kind == "btn" else {"key": {"type": "qcode", "data": what}}
        vm.qmp("input-send-event", events=[{"type": kind, "data": {"down": down} | data} for down in states])
        time.sleep(.2 * SLOW)

    asked = 0

    def kwin(expression):
        """What KWin says about its windows, with a script that prints it."""
        nonlocal asked
        asked += 1   # so that a late answer is never taken for the next one's
        answer = f"ANSWER{asked} "
        script = base64.b64encode(f'print("{answer}" + ({expression}))'.encode()).decode()
        return vm.run(f"echo {script} | base64 -d > /tmp/ask.js; s=org.kde.kwin.Scripting;"
                      " qdbus6 org.kde.KWin /Scripting $s.unloadScript ask >/dev/null;"
                      " qdbus6 org.kde.KWin /Scripting $s.loadScript /tmp/ask.js ask >/dev/null;"
                      " qdbus6 org.kde.KWin /Scripting $s.start; sleep 3;"
                      " journalctl --user -b --no-pager -o cat | grep -o '" + answer + ".*' | tail -1")[1].removeprefix(answer)

    def place(program):
        """Place and size of the first window of a program."""
        return map(int, kwin(f'workspace.windowList().filter(w => w.resourceClass == "{program}")'
                             '.map(w => [w.x, w.y, w.width, w.height].map(Math.round))[0]').split(","))

    def page(name, screenshot):
        """Open a page of Customize."""
        vm.key("shift")   # the screen dims after five idle minutes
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

    def start():
        """The Start menu and apps on the desktop, all with the mouse, as on Windows."""
        def click(x, y, button="left", times=1):
            vm.point(x, y)
            time.sleep(.3 * SLOW)   # the first movement only shows the name of what is there
            vm.point(x + 1, y)
            for _ in range(times):
                for down in (True, False):
                    vm.qmp("input-send-event", events=[{"type": "btn", "data": {"button": button, "down": down}}])
                    time.sleep(.1)   # a hand is not faster, and clicks in the same moment are lost

        def shows(area, act):
            """Whether something new comes up in a part of the display."""
            before = vm.rows(**area)
            act()
            shown = vm.wait_for_change(before, 20 * SLOW, **area)
            vm.settle(20 * SLOW)
            return shown

        def desktop():
            return vm.run("ls ~/Desktop")[1].split("\n")

        def programs():
            """The applications that the Start menu shows pinned, from top to bottom."""
            return vm.run("for f in $(sed -n 's/.*<default>\\(firefox[^<]*\\)<.*/\\1/p' /usr/share/plasma/plasmoids/com.cazonet.valcon.launcher/contents/config/main.xml"
                          " | tr , ' '); do [ ! -e /usr/share/applications/$f ] || echo $f; done")[1].split()

        # The right part of the menu: the tip above the falcon does not reach it.
        sheet, free = dict(left=450, top=360, right=730, bottom=960), dict(left=1250, top=300, right=1450, bottom=500)
        corner = dict(left=1780, top=0, right=1910, bottom=120)
        vm.run("rm -f ~/Desktop/*; pkill -x konsole")
        vm.point(1300, 800)
        vm.settle(20 * SLOW)
        check("The falcon opens the Start menu", shows(sheet, lambda: click(48, 1036)))
        vm.screenshot("0-start-menu")
        check("\"All apps\" shows every application", shows(sheet, lambda: click(211, 888)))
        vm.screenshot("0-start-menu-all")
        check("A group shows its apps", shows(sheet, lambda: click(95, 483)))
        vm.screenshot("0-start-menu-group")
        check("\"Back\" returns to the pinned apps", shows(sheet, lambda: click(95, 886)))

        pinned = programs()

        def choose(app, times):
            """Open the menu of a pinned app, and choose an entry of it."""
            click(130, 382 + 63 * pinned.index(app), "right")
            time.sleep(3 * SLOW)
            vm.settle(20 * SLOW)
            for _ in range(times):
                vm.key("down")
                time.sleep(.3 * SLOW)
            vm.screenshot("0-start-menu-app")
            vm.key("ret")

        choose("valcon-store.desktop", 1)     # the last one, so that the others keep their places
        rc, _ = vm.wait("grep '^favorites=' ~/.config/plasma-org.kde.plasma.desktop-appletsrc | grep -v valcon-store", 20 * SLOW)
        check("Its menu unpins an app", rc == 0)
        vm.settle(20 * SLOW)
        added = shows(corner, lambda: choose("valcon-files.desktop", 2))
        vm.key("esc")
        found = desktop()
        check("Its menu puts an app on the desktop", len(found) == 1 and found[0].endswith(".desktop"), " ".join(found))
        vm.settle(20 * SLOW)
        vm.screenshot("0-desktop-icon")

        def drag():
            vm.point(1850, 80)
            send("btn", "left", True)
            for step in range(1, 9):
                vm.point(1850 - 500 * step // 8, 80 + 320 * step // 8)
                time.sleep(.2 * SLOW)
            send("btn", "left", False)

        moved = shows(free, drag)
        vm.point(960, 800)
        vm.settle(20 * SLOW)
        vm.screenshot("0-desktop-icon-moved")
        check("The icon shows there and can be moved", added and moved and desktop() == found)
        program = vm.run("grep -m1 -o '^Exec=[^ ]*' ~/Desktop/*.desktop")[1].removeprefix("Exec=")
        click(1354, 390, times=2)
        rc, out = vm.wait(f"pgrep -af '{program}'", 30 * SLOW)
        vm.settle(20 * SLOW)
        vm.screenshot("0-desktop-icon-opened")
        check("A double click opens the app", rc == 0 and program, f"{program}: {out}")
        vm.run(f"pkill -f '{program}'")
        vm.settle(20 * SLOW)
        click(1354, 390)
        vm.key("delete")
        rc, _ = vm.wait("test -z \"$(ls ~/Desktop)\"", 20 * SLOW)
        check("The Delete key takes it off the desktop, and the app stays", rc == 0 and vm.run(f"command -v {program}")[0] == 0)
        click(48, 1036)
        time.sleep(3 * SLOW)
        vm.settle(20 * SLOW)
        click(540, 467)
        rc, _ = vm.wait("pgrep -x valcon-files", 30 * SLOW)
        vm.settle(20 * SLOW)
        vm.screenshot("0-start-menu-documents")
        check("The Start menu opens the folder with the documents", rc == 0)
        vm.run("pkill -x valcon-files")

    def bar():
        """The three pieces of the bar, where they always show, where they hide, and where they were moved to."""
        def pieces():
            """Edge, alignment and hiding of each panel, as Plasma knows them."""
            return vm.run("qdbus6 org.kde.plasmashell /PlasmaShell org.kde.PlasmaShell.evaluateScript"
                          " 'for (const p of panels()) print(p.location + \" \" + p.alignment + \" \" + p.hiding + \"\\n\")'")[1].split("\n")

        def stand(edge, hiding):
            return sorted(filter(None, pieces())) == [f"{edge} {side} {hiding}" for side in ("center", "left", "right")]

        hiding = vm.run("valcon-desktop dock-hiding")[1]
        check("The bar has three pieces at the lower edge, which make room for a window of full size", hiding == "dodgewindows" and stand("bottom", "dodgewindows"), f"{hiding}; {pieces()}")
        # A window whose program names an icon that nobody has. Its mark is orange, and above that is its icon.
        program = base64.b64encode(b"from PySide6.QtWidgets import QApplication, QLabel\napp = QApplication(['plain'])\napp.setDesktopFileName('plain')\n"
                                   b"window = QLabel('Plain')\nwindow.show()\napp.exec()\n").decode()
        vm.run(f"echo {program} | base64 -d > /tmp/plain.py; mkdir -p ~/.local/share/applications;"
               " printf '[Desktop Entry]\\nType=Application\\nName=Plain\\nExec=plain\\nIcon=nobody-has-it\\n' > ~/.local/share/applications/plain.desktop;"
               " kbuildsycoca6 >/dev/null 2>&1; (setsid python3 /tmp/plain.py >/dev/null 2>&1 &)")
        end, bright = time.time() + 40 * SLOW, 0
        while bright < 40 and time.time() < end:
            time.sleep(2)
            marks = sorted(x for row in vm.rows(left=80, right=840, top=1058, bottom=1072) for x, dot in enumerate(row.hex(" ", 3).split()) if dot == "ff9a1f")
            if marks:
                middle = 80 + (marks[0] + marks[-1]) // 2
                bright = sum(min(row[i:i + 3]) > 180 for row in vm.rows(left=middle - 14, right=middle + 14, top=1022, bottom=1054) for i in range(0, len(row), 3))
        vm.screenshot("1-no-icon")
        check("A window whose program has no icon gets a general one in the bar", bright >= 40, f"{bright} bright pixels, {len(marks)} in the mark")
        vm.run("pkill -f /tmp/plain.py; rm ~/.local/share/applications/plain.desktop; kbuildsycoca6 >/dev/null 2>&1")
        vm.run("valcon-desktop dock-hiding autohide")
        vm.point(960, 500)
        time.sleep(3 * SLOW)
        vm.settle(20 * SLOW)
        vm.screenshot("1-desktop")
        # Where the applications, the clock and the status icons come up
        strips = {260: dict(left=20, right=500, top=1000), 960: dict(left=870, right=1050, top=1000), 1800: dict(left=1670, right=1900, top=1000)}
        rest = {x: vm.rows(**strip) for x, strip in strips.items()}

        def becomes(x, shown, seconds):
            """Wait until this piece of the bar is there, or gone."""
            end = time.time() + seconds
            while (sum(a != b for a, b in zip(rest[x], vm.rows(**strips[x]))) > 20) != shown:
                if time.time() > end:
                    return False
                time.sleep(.5)
            return True

        came = {}
        for x in strips:
            vm.point(x, 1079)
            came[x] = becomes(x, True, 5 * SLOW)
            vm.screenshot(f"2-bar-{x}")
            vm.point(960, 500)
            came[x] = came[x] and becomes(x, False, 5 * SLOW)
        check("Where the bar is set to hide, the pointer brings each piece out at the edge", stand("bottom", "autohide") and all(came.values()), str(came))
        quick = []
        for _ in range(5):
            vm.point(960, 1079)
            vm.point(960, 500)
            time.sleep(2 * SLOW)
            quick.append(becomes(960, False, 5 * SLOW))
        check("It also hides after a very quick touch", all(quick), str(quick))
        vm.run("valcon-desktop dock-hiding dodgewindows")

        # The bar must come up at its own edge below a window, after a move, and after the screen
        # got another size, as it does with the window of a virtual machine.
        open_terminal("2-terminal")
        state = ('[workspace.windowList().filter(w => w.dock && !w.hidden).length].concat(workspace.windowList().filter(w => w.resourceClass == "org.kde.konsole")'
                 '.map(w => [w.x, w.y, w.width, w.height].map(Math.round).join(","))).join(" ")')

        def becomes_state(right):
            end = time.time() + 20 * SLOW
            while not right(found := kwin(state).split()) and time.time() < end:
                time.sleep(1)
            return right(found), found

        beside = becomes_state(lambda w: len(w) == 2 and w[0] == "3" and int(w[1].split(",")[1]) + int(w[1].split(",")[3]) < 1010)
        kwin("workspace.activeWindow.setMaximize(true, true)")
        full = becomes_state(lambda w: w == ["0", "0,0,1920,1080"])
        kwin("workspace.activeWindow.setMaximize(false, false)")
        back = becomes_state(lambda w: w == beside[1])
        check("A window of full size gets the whole screen, and after it the bar is there again", beside[0] and full[0] and back[0], f"{beside[1]}, {full[1]}, {back[1]}")
        kwin("workspace.activeWindow.setMaximize(true, true)")

        def comes(x, y, **strip):
            """Whether something comes up in this part of the display when the pointer touches the edge."""
            vm.point(960, 500)
            time.sleep(3 * SLOW)
            vm.settle(10 * SLOW)
            before, end = vm.rows(**strip), time.time() + 5 * SLOW
            vm.point(x, y)
            while time.time() < end:
                if sum(a != b for a, b in zip(before, vm.rows(**strip))) > 25:
                    return True
                time.sleep(.5)
            return False

        vm.run("valcon-desktop dock right")
        right = comes(1919, 540, left=1870, top=400, bottom=680)
        vm.screenshot("2-dock-right")
        vm.run("valcon-desktop dock left")
        left = comes(0, 540, right=50, top=400, bottom=680)
        vm.screenshot("2-dock-left")
        vm.run("valcon-desktop dock bottom")
        bottom = all(comes(x, 1079, **strip) for x, strip in strips.items())
        vm.screenshot("2-dock-bottom")
        check("A bar that a window covers comes up where it was moved to", right and bottom and left and stand("bottom", "dodgewindows"),
              f"right {right}, bottom {bottom}, left {left}; {pieces()}")
        rc, out = vm.run("m=$(kscreen-doctor -o | sed 's/\\x1b\\[[0-9;]*m//g' | grep -o '1280x[0-9]*@[0-9.]*' | head -1);"
                         " kscreen-doctor output.1.mode.$m >/dev/null 2>&1; echo $m")
        time.sleep(3 * SLOW)
        height = int(out.split("@")[0].split("x")[1]) if "x" in out else 0
        low = height and comes(960, 1079, left=400, right=880, top=height - 70)
        vm.screenshot("2-small-screen")
        check("With another size of the screen the bar comes up at its edge", rc == 0 and low, out)
        # The new state, or the next terminal opens maximized.
        vm.run("pkill -x konsole; sleep 2; cp /etc/skel/.local/state/konsolestaterc ~/.local/state/;"
               " kscreen-doctor output.1.mode.1920x1080@60 >/dev/null 2>&1")
        vm.point(960, 500)
        vm.settle(20 * SLOW)
        vm.screenshot("2-full-screen")

    def terminal():
        """Its settings, its keys and its prompt."""
        vm.run("valcon-desktop tiling off")   # so that the window has a size of its own
        rc, out = vm.run("valcon-terminal | grep -c font-size; valcon-terminal | grep -c '^\\* [a-z]'")
        check("Terminal: lists its settings, none changed at first", out.split() == ["1", "0"], out.replace("\n", " "))
        lines, size = map(int, vm.run("valcon-info --greeting | wc -lc")[1].split())
        check("Terminal: the greeting is a falcon beside four lines", lines == 5 and size < 1000, f"{lines} lines, {size} bytes")
        # The waits are for Bash to start and to load what completes each command.
        rc, out = vm.run(f"mkdir -p ~/Documents && touch ~/Documents/Tab-1.txt && cd && (sleep {3 * SLOW}; printf 'echo doc\\t'; sleep {3 * SLOW};"
                         f" printf '\\n'; sleep {SLOW}; printf 'echo documents/tab\\t'; sleep {2 * SLOW}; printf '\\nexit\\n') | TERM=xterm-256color script -qc 'bash -i' /dev/null"
                         " | sed 's/\\x1b[^a-zA-Z]*[a-zA-Z]//g'; rm ~/Documents/Tab-1.txt")
        out = out.replace("\r", "\n")
        check("Terminal: Tab finds files and folders also in the wrong case",
              re.search(r"^Documents/\s*$", out, re.M) and re.search(r"^/.*/Documents/Tab-1.txt\s*$", out, re.M), out[-300:])
        open_terminal("3-terminal")
        x, y, width, height = place("org.kde.konsole")
        title = {"left": x + 16, "right": x + width - 16, "top": y, "bottom": y + 36}   # not the corners, where the wallpaper shows
        before = vm.rows(**title)
        vm.run("qdbus6 org.kde.KWin /KWin org.kde.KWin.reconfigure")   # as every setting of the windows does
        time.sleep(2 * SLOW)
        vm.settle(10 * SLOW)
        moved = sum(x != y for x, y in zip(before, vm.rows(**title)))
        check("The title bar stays as it is when a setting changes", moved < 5, f"{moved} rows differ")
        for _ in range(3):   # after two, each part is higher than wide at the latest
            vm.key("alt", "s")
            time.sleep(4 * SLOW)
        views = konsole("/Windows/1 viewHierarchy")   # [side by side], {one above the other}, one line for each tab
        vm.screenshot("4-splits")
        check("Alt+S splits the terminal, each time in the direction that fits",
              konsole("/Windows/1 sessionCount") == "4" and "[" in views and "{" in views, views)
        vm.key("ctrl", "shift", "w")
        time.sleep(4 * SLOW)
        vm.key("ctrl", "shift", "t")
        time.sleep(4 * SLOW)
        views = konsole("/Windows/1 viewHierarchy")
        check("Konsole's own shortcuts still work beside it",
              konsole("/Windows/1 sessionCount") == "4" and len(views.splitlines()) == 2, views.replace("\n", " "))

        # A change must reach the terminal that is already open.
        def orange():
            """Pixels in the color of the falcon beside the greeting. The prompt and the cursor below have the same color."""
            x, y, width, height = place("org.kde.konsole")
            return sum(row.count(bytes.fromhex("FF9A1F")) for row in vm.rows(left=x + 8, right=x + width // 3, top=y + 50, bottom=y + 160))

        open_terminal("5-terminal-again")
        before = orange()
        rc, out = vm.run("valcon-terminal background '#123456' && valcon-terminal opacity 100 && valcon-terminal cursor bar")
        vm.settle(10 * SLOW)
        seen = color(960, 640)
        check("An open terminal changes color right away", rc == 0 and seen == "#123456", f"{out} {seen}")
        after = orange()
        check("The falcon stays in it", before > 500 and after > .9 * before, f"{before} orange pixels, then {after}")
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
        vm.key("alt", "s")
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
        before = vm.run("valcon-terminal")[1]
        x, y, width, height = place("valcon-customize")
        vm.point(x + .75 * width, y + .72 * height)   # the font list and the sliders pass below it while the page scrolls
        for _ in range(15):
            send("btn", "wheel-down", True, False)
        time.sleep(3 * SLOW)
        vm.screenshot("9-terminal-page-end")
        check("Scrolling the page changes no setting", vm.run("valcon-terminal")[1] == before)
        vm.run("valcon-terminal reset; valcon-desktop theme plume")
        rc, out = vm.run("ls ~/.local/share/konsole/*.profile ~/.local/share/konsole/*.colorscheme 2>/dev/null;"
                         " kreadconfig6 --file konsolerc --group 'Desktop Entry' --key DefaultProfile;"
                         " kreadconfig6 --file konsolerc --group TabBar --key TabBarVisibility;"
                         " valcon-terminal | grep '^\\* [a-z]'")
        check("Terminal reset leaves nothing behind", out.split() == ["ValconPlume.profile", "AlwaysShowTabBar"], out)

        # A folder from a client can hold a branch name with codes for the terminal, or a pipe.
        rc, out = vm.run("mkdir -p /tmp/client/.git /tmp/pipe/.git; mkfifo /tmp/pipe/.git/HEAD;"
                         " printf 'ref: refs/heads/a\\033]0;pwned\\007b\\n' > /tmp/client/.git/HEAD;"
                         " TERM=xterm timeout 20 bash -c '. /usr/share/valcon/bashrc; cd /tmp/client; __valcon_prompt;"
                         " printf %s \"${PS1@P}\" | cat -v; cd /tmp/pipe; __valcon_prompt; echo; echo not blocked'")
        check("A client's folder can neither send codes through the prompt nor block it",
              "a??0?pwned?b" in out and out.endswith("not blocked"), out.replace("\n", " "))

    def tiling():
        """Off, on, other gaps while it runs, and off again."""
        places = ('workspace.windowList().filter(w => w.resourceClass == "org.kde.konsole")'
                  '.map(w => [w.x, w.y, w.width, w.height].map(Math.round).join(",")).join(" ")')

        vm.run("valcon-desktop dock-hiding autohide")   # the places below are counted from the edge of the display

        def windows(expected, seconds=20 * SLOW):
            """Place and size of each terminal window, once they are as expected."""
            end = time.time() + seconds
            while True:
                found = [tuple(map(int, g.split(","))) for g in re.findall(r"-?\d+,-?\d+,\d+,\d+", kwin(places))]
                if expected(found) or time.time() > end:
                    return expected(found), found

        vm.run("valcon-desktop tiling off; pkill -f valcon-customize; pkill -x konsole; sleep 2")
        for n in (1, 2):
            vm.key("meta_l", "ret")
            vm.wait(f"[ $(pgrep -xc konsole) = {n} ]", 20 * SLOW)
        ok, free = windows(lambda w: len(w) == 2)
        vm.run("valcon-desktop tiling on")
        ok, found = windows(lambda w: len(w) == 2 and w[0][0] + w[0][2] <= w[1][0])
        check("Snapping puts windows side by side", ok, str(found))
        vm.run("for n in 3 4 5; do (konsole --separate >/dev/null 2>&1 &); done")
        ok, many = windows(lambda w: len(w) == 5 and sorted(x < w[-1][0] for x, *_ in w) == [False] * 3 + [True] * 2, 60 * SLOW)
        check("Five windows share both halves, two and three", ok, str(many))
        vm.run("pgrep -x konsole | tail -n 3 | xargs kill")
        ok, found = windows(lambda w: w == found)
        check("With the last two they are side by side again", ok, str(found))
        first = 'workspace.windowList().filter(w => w.resourceClass == "org.kde.konsole")[0]'
        kwin(f"[workspace.activeWindow = {first}, {first}.fullScreen = true].length")
        time.sleep(SLOW)
        top = "(() => { const w = workspace.stackingOrder.filter(w => w.normalWindow).pop(); return w.fullScreen + ' ' + w.active; })()"
        full = kwin(top)
        kwin('(workspace.activeWindow = workspace.windowList().filter(w => w.resourceClass == "org.kde.konsole")[1]).caption')
        time.sleep(SLOW)
        chosen = kwin(top)
        check("The window that the user goes to shows in front of one in full screen",
              full == "true true" and chosen == "false true", f"{full}, then {chosen}")
        kwin(f"[{first}.fullScreen = false].length")
        ok, found = windows(lambda w: len(w) == 2 and w[0][0] + w[0][2] <= w[1][0])
        vm.run("(python3 -c \"import sys; from PySide6.QtWidgets import QApplication, QLabel;"
               " app = QApplication(sys.argv); app.setDesktopFileName('steam_app_1'); w = QLabel('Game'); w.resize(800, 500);"
               " w.show(); app.exec()\" >/dev/null 2>&1 & echo $! > /tmp/game)")
        game = ""
        for _ in range(10):
            game = kwin('workspace.windowList().filter(w => w.resourceClass == "steam_app_1").map(w => w.clientGeometry.width + " " + w.clientGeometry.height).join()')
            if game[:1].isdigit():
                break
        check("A game keeps its own size, and the snapped windows stay", ok and game == "800 500" and windows(lambda w: w == found)[0], game)
        vm.run("kill $(cat /tmp/game)")
        vm.run("valcon-desktop gaps 60")
        ok, found = windows(lambda w: len(w) == 2 and w[0][0] == 60 and w[1][0] - w[0][0] - w[0][2] == 60)
        check("Other gaps apply at once", ok, str(found))
        vm.run("valcon-desktop dock-hiding none")
        room = windows(lambda w: len(w) == 2 and all(a[:3] == b[:3] and a[3] < b[3] - 50 for a, b in zip(w, found)))
        vm.run("valcon-desktop dock-hiding autohide")
        again = windows(lambda w: w == found)
        check("Snapped windows make room for a bar that stays, and use its place when it hides", room[0] and again[0],
              f"{room[1]}, then {again[1]}")
        vm.run("valcon-desktop tiling off")
        ok, found = windows(lambda w: w == free)
        check("Without snapping the windows get their own places and sizes back", ok, f"{free}, then {found}")
        vm.key("meta_l", "ret")
        ok, found = windows(lambda w: len(w) == 3)
        check("A new window is no longer snapped", ok and found[:2] == free and found[2][2:] == free[1][2:], str(found))
        vm.run("pkill -x konsole; valcon-desktop dock-hiding dodgewindows")

    def pictures():
        """Wallpapers and the accent color."""
        vm.run("pkill -f valcon-customize")
        rc, out = vm.run("valcon-desktop wallpaper | wc -l; valcon-desktop wallpaper current")
        check("Lists 11 wallpapers beside the theme's", out.split() == ["12", "theme"], out.replace("\n", " "))
        for name in ("blades", "snow"):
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
        vm.run("sudo loginctl lock-sessions")
        time.sleep(5 * SLOW)
        vm.settle(20 * SLOW)
        vm.screenshot("11-lock-screen")
        seen = color(100, 700)
        red, green, blue = bytes.fromhex(seen[1:])   # the lock screen may darken it
        check("The lock screen shows the own picture too", red + 15 < green and green + 15 < blue, seen)
        vm.run("sudo loginctl unlock-sessions")
        time.sleep(3 * SLOW)
        check("The Wallpapers page opens", page("wallpapers", "12-wallpapers-page"))
        vm.key("shift")
        vm.run("valcon-desktop theme plume; valcon-desktop accent '#22CC88'")
        vm.settle(20 * SLOW)
        vm.screenshot("13-accent")
        found = sum(row.count(bytes.fromhex("22CC88")) for row in vm.rows(left=600, top=150, right=1560, bottom=960))
        check("An open window has exactly the chosen accent color", found > 100, f"{found} pixels")   # the frame of the chosen picture
        vm.run("valcon-desktop accent theme")
        check("The Themes page opens", page("themes", "13-themes-page"))
        for key in ("tab", "tab", "tab", "right"):      # past two buttons to the chosen picture, and to the next one
            vm.key(key)
            time.sleep(.3 * SLOW)
        early = vm.run("valcon-desktop theme | grep '^\\*'")[1]
        vm.key("ret")
        rc, out = vm.wait("valcon-desktop theme | grep '^\\* arctic'", 20 * SLOW)
        vm.settle(20 * SLOW)
        vm.screenshot("13-themes-page-arctic")
        check("A theme can be chosen with the keyboard, and only Enter chooses", early.startswith("* plume") and rc == 0, f"{early}, then {out}")
        vm.run("valcon-desktop reset; pkill -f valcon-customize")
        rc, out = vm.run("valcon-desktop wallpaper current; valcon-desktop accent; valcon-desktop dock-hiding; ls ~/.local/share/wallpapers | wc -l")
        check("Reset goes back to the theme and keeps the own picture", out.split() == ["theme", "theme", "dodgewindows", "1"], out.replace("\n", " "))
        vm.settle(20 * SLOW)
        falcon = sum(row.count(bytes.fromhex("FF9A1F")) for row in vm.rows(left=20, right=72, top=1010, bottom=1066))
        check("The falcon in the bar has the color of the theme again", falcon > 100, f"{falcon} pixels")

    def shortcuts():
        """The keys that desktop_test.py does not press."""
        def press(name, keys, command, screenshot):
            """Press a shortcut: its program must run, and something must show."""
            before = vm.rows()
            vm.key(*keys)
            rc, out = vm.wait(command, 20 * SLOW)
            shown = vm.wait_for_change(before, 20 * SLOW)
            vm.settle(20 * SLOW)
            vm.screenshot(screenshot)
            check(name, rc == 0 and shown, out[:200])

        rc, out = vm.run("valcon-desktop shortcuts | grep -c Meta; valcon-desktop shortcuts | grep 'Not set'")
        check("Every shortcut in the list has a key", rc == 1 and int(out) > 35, out)
        press("Meta+/ shows all shortcuts", ("meta_l", "slash"), "pgrep -f 'valcon-customize shortcuts'", "14-shortcuts")
        # Without 3D graphics there is no overview, and the search lists the windows.
        press("Meta+W shows all windows", ("meta_l", "w"), "qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.activeEffects | grep overview"
              " || { qdbus6 org.kde.KWin /Effects org.kde.kwin.Effects.isEffectSupported overview | grep false; pgrep -x krunner; }", "15-overview")
        vm.key("esc")
        time.sleep(2 * SLOW)
        press("Meta+Esc opens Task Monitor", ("meta_l", "esc"), "pgrep -f valcon-monitor", "16-monitor")
        vm.run("pkill -f valcon-monitor")   # while its graphs move, the display never settles
        press("Meta+E opens the files", ("meta_l", "e"), "pgrep -x valcon-files", "17-files")
        press("Meta+I opens the Inspector", ("meta_l", "i"), "pgrep -f valcon-inspector", "18-inspector")
        press("Meta+N opens the Vault", ("meta_l", "n"), "pgrep -f valcon-vault", "19-vault")
        first = kwin("workspace.activeWindow.resourceClass")
        send("key", "meta_l", True)
        for _ in range(2):
            send("key", "tab", True, False)
        time.sleep(2 * SLOW)
        vm.screenshot("20-switcher")
        send("key", "meta_l", False)
        time.sleep(2 * SLOW)
        now = kwin("workspace.activeWindow.resourceClass")
        check("Meta+Tab goes on to the third window", first.endswith("vault") and now.endswith("valcon-files"), f"{first}, then {now}")
        for key, name in (("r", "valcon-recon"), ("a", "valcon-ai")):
            if vm.run(f"command -v {name}")[0] == 0:   # not every image has them
                press(f"Meta+{key.upper()} opens {name}", ("meta_l", key), f"pgrep -f {name}", f"20-{name}")
        # KWin's own screenshot effect needs 3D graphics, ours takes over without them.
        saved = "ls ~/Pictures/Screenshots | wc -l; file ~/Pictures/Screenshots/* | tail -1; qdbus6 org.kde.klipper /klipper getClipboardContents"
        vm.run("rm -rf ~/Pictures/Screenshots")
        press("Meta+Shift+S opens the choice of an area", ("meta_l", "shift", "s"), "pgrep -x spectacle", "21-area")
        time.sleep(4 * SLOW)
        vm.point(400, 300)
        send("btn", "left", True)
        for step in range(1, 6):
            vm.point(400 + 80 * step, 300 + 40 * step)
            time.sleep(.2 * SLOW)
        send("btn", "left", False)
        time.sleep(6 * SLOW)
        out = vm.run(saved)[1]
        vm.screenshot("21-area-taken")
        check("Letting go saves and copies the area", re.search(r"^1$", out, re.M) and len(re.findall(r"\b(?:39[89]|40\d) ?x ?(?:19[89]|20\d)\b", out)) == 2, out)
        for keys, what in ((("print",), "the whole screen"), (("meta_l", "print"), "the active window")):
            vm.run("rm -rf ~/Pictures/Screenshots")
            vm.key(*keys)
            time.sleep(8 * SLOW)
            out = vm.run(saved)[1]
            sizes = re.findall(r"\b(\d+) ?x ?(\d+)\b", out)
            whole = ("1920", "1080")
            check(f"{'+'.join(keys)} saves and copies {what}",
                  len(sizes) == 2 and sizes[0] == sizes[1] and (sizes[0] == whole) == (what == "the whole screen"), out)
        vm.run("pkill spectacle; pkill valcon-files; pkill -f valcon-inspector; pkill -f valcon-vault; pkill -f valcon-monitor;"
               " pkill -f valcon-recon; pkill -f valcon-ai; pkill -f valcon-customize")
        vm.settle(20 * SLOW)
        before = vm.rows()
        vm.key("meta_l", "v")
        check("Meta+V shows what was copied", vm.wait_for_change(before, 20 * SLOW))
        vm.settle(20 * SLOW)
        vm.screenshot("22-copied")
        vm.key("esc")

    try:
        vm.serial_console()
        vm.expect(r"valcon login:", 200 * SLOW)
        vm.serial.sendall(b"valcon\n")
        vm.expect(r"\$ ", 60 * SLOW)
        vm.serial.sendall(b"export TERM=dumb SYSTEMD_PAGER= PS1='$ '; stty -echo cols 1000\n")
        time.sleep(2)
        if a.graphics:
            vm.run(f"echo VALCON_GRAPHICS={a.graphics} | sudo tee -a /etc/environment; sudo systemctl restart sddm; sleep 5")
        vm.wait(DESKTOP_READY, 300 * SLOW)
        time.sleep(10 * SLOW)
        vm.run(SESSION)
        vm.run("kwriteconfig6 --file kscreenlockerrc --group Daemon --key Autolock false;"
               " qdbus6 org.freedesktop.ScreenSaver /ScreenSaver org.kde.screensaver.configure")   # the test takes long

        for run_part in (start, bar, terminal, tiling, pictures, shortcuts):
            if not a.only or run_part.__name__ in a.only:
                run_part()
        vm.serial.sendall(b"sudo systemctl poweroff\n")
        vm.proc.wait(90 * SLOW)
    finally:
        vm.proc.kill()
        good = sum(c["passed"] for c in checks)
        if not a.only:
            (a.results / "results.json").write_text(json.dumps({"image": a.iso.name, "checks": checks}, indent=2) + "\n")
        print(f"{good} of {len(checks)} checks passed")
    raise SystemExit(good != len(checks))


if __name__ == "__main__":
    main()
