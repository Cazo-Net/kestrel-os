#!/usr/bin/env python3
"""Boot the desktop ISO in QEMU and check the terminal settings in it.

Changes settings with valcon-terminal, looks at the real terminal, presses the shortcuts and
opens the Terminal page of Valcon Customize. Results go to tests/results/terminal/.
"""
import argparse, json, pathlib, time

from desktop_test import KVM, TOP, VERSION, VM, HERE
from inspector_test import SESSION, SLOW


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--iso", type=pathlib.Path, default=TOP / f"output-desktop/valcon-desktop-{VERSION}-amd64.iso")
    p.add_argument("--results", type=pathlib.Path, default=HERE / "results/terminal")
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

        rc, out = vm.run("valcon-terminal | grep -c font-size; valcon-terminal | grep -c '^\\* [a-z]'")
        check("Lists its settings, none changed at first", out.split() == ["1", "0"], out.replace("\n", " "))
        open_terminal("1-default")

        # A change must reach the terminal that is already open.
        rc, out = vm.run("valcon-terminal background '#123456' && valcon-terminal opacity 100 && valcon-terminal cursor bar")
        vm.settle(10 * SLOW)
        seen = color(960, 640)
        check("An open terminal changes color right away", rc == 0 and seen == "#123456", f"{out} {seen}")
        vm.screenshot("2-changed-while-open")

        rc, out = vm.run("for s in 'colors ValconForest' 'font Hack' 'font-size 16' 'prompt two-line' 'greeting off'"
                         " 'tab-bar always' 'tab-position bottom' 'accent #FF66CC'; do valcon-terminal $s || exit 1; done;"
                         " valcon-terminal keys new-tab Ctrl+T; valcon-terminal | grep -c '^\\* [a-z]'")
        check("Settings are saved", rc == 0 and out.split()[-1:] == ["11"], out)
        open_terminal("3-customized")
        font = vm.run("kreadconfig6 --file ~/.local/share/konsole/ValconCustom.profile --group Appearance --key Font; fc-match Hack family")[1]
        check("A new terminal uses the chosen font", font.startswith("Hack,16") and font.endswith("Hack"), font)
        before = konsole("/Windows/1 sessionCount")
        vm.key("ctrl", "t")
        time.sleep(4 * SLOW)
        after = konsole("/Windows/1 sessionCount")
        check("The new shortcut opens a tab", (before, after) == ("1", "2"), f"{before} tab, then {after}")
        vm.key("ctrl", "shift", "9")   # Ctrl+(
        time.sleep(4 * SLOW)
        split = konsole("/Windows/1 sessionCount")
        check("Konsole's own shortcut still splits the view", split == "3", f"{split} sessions")
        vm.screenshot("4-tabs-and-split")

        vm.run("valcon-desktop theme light")
        vm.settle(20 * SLOW)
        rc, out = vm.run("valcon-terminal | grep -E '^\\S? *(colors|font) '; grep Parent ~/.local/share/konsole/ValconCustom.profile")
        check("A new desktop theme keeps what the user chose", "ValconForest" in out and "Hack" in out and "ValconLight" in out,
              " ".join(out.split()[:12]))
        rc, out = vm.run("valcon-terminal colors nothing; valcon-terminal opacity 5; valcon-terminal font-size abc;"
                         " valcon-terminal keys copy Ctrl+T")
        check("Values that make no sense are refused", rc != 0 and len(out.splitlines()) == 4, out.replace("\n", "; "))

        vm.run("pkill -x konsole; (kstart -- valcon-customize terminal >/dev/null 2>&1 &)")
        time.sleep(8 * SLOW)
        vm.settle(20 * SLOW)
        vm.screenshot("5-customize-page")
        check("The Terminal page opens", vm.run("pgrep -f 'valcon-customize terminal'")[0] == 0)
        vm.run("pkill -f 'valcon-customize terminal'")

        vm.run("valcon-terminal reset; valcon-desktop theme dark")
        rc, out = vm.run("ls ~/.local/share/konsole/*.profile ~/.local/share/konsole/*.colorscheme 2>/dev/null;"
                         " kreadconfig6 --file konsolerc --group 'Desktop Entry' --key DefaultProfile;"
                         " kreadconfig6 --file konsolerc --group TabBar --key TabBarVisibility")
        check("Reset leaves nothing behind", out == "ValconDark.profile", out)
        open_terminal("6-after-reset")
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
