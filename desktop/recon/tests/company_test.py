#!/usr/bin/env python3
"""Scan a made-up company with the real tools, from the first click to the PDF.

Everything happens in a sealed container: it has no network, and the company exists only
inside it. Run it as root in Debian 13 with the packages in ../packages.list, Valcon's scan
tools, dnsmasq, iproute2, openssl and poppler-utils:

    docker run --rm --privileged --network none -v "$PWD/../../..:/src:ro" -v "$PWD/results:/results" \\
        IMAGE /src/desktop/recon/tests/company_test.py --results /results

It saves screenshots, the report and results.json. Exit status is 0 when every check passes.
Subfinder is replaced by a stand-in, because it needs the internet. With Valcon AI installed,
--explain also asks the model about one issue. --bounty starts from the scope file of a made-up bug bounty
program instead of a client's approval, and checks that its header and its exclusions reach the tools.
"""
import argparse
import json
import os
import pathlib
import subprocess
import sys
import time
import tomllib

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
DESKTOP = pathlib.Path(__file__).resolve().parents[2]
for part in ("ai", "recon", "apps"):
    tree = DESKTOP / part / f"includes/usr/lib/valcon-{part}"
    sys.path.insert(0, str(tree) if tree.is_dir() else f"/usr/lib/valcon-{part}")
sys.path.append(str(DESKTOP / "desktops/kde/includes/usr/lib/valcon"))      # what all of Valcon's windows are made of

import fake_company  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPalette  # noqa: E402
from PySide6.QtWidgets import QApplication, QCheckBox, QPlainTextEdit, QPushButton  # noqa: E402

from valcon_ai import program  # noqa: E402
from valcon_ai.cli import create  # noqa: E402
from valcon_ai.program import TEMPLATES  # noqa: E402
from valcon_recon import bounty, recon, settings, window  # noqa: E402
from valcon_recon.recon import OPEN  # noqa: E402

checks = []
HEADER = "X-Bug-Bounty: valcon-test"
SCOPE = """identifier,asset_type,instruction,eligible_for_bounty,eligible_for_submission,max_severity
northwind.test,URL,Main site,true,true,critical
*.northwind.test,WILDCARD,,true,true,critical
payroll.northwind.test,URL,Run by a partner,false,false,none
https://status.northwind.test/history,URL,,false,false,none
10.77.0.8/29,CIDR,Office,true,true,critical
"""


def check(name, ok, detail=""):
    checks.append({"check": name, "passed": bool(ok), "detail": detail})
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)


def themed(name):
    """A plain Qt session in the colours of a Valcon theme."""
    app = QApplication([])
    app.setStyle("Fusion")
    ui = tomllib.loads((DESKTOP / f"desktops/kde/themes/{name}.toml").read_text())["ui"]
    palette, role = QPalette(), QPalette.ColorRole
    for r, key in ((role.Window, "window"), (role.Base, "view"), (role.Button, "button"), (role.WindowText, "text"), (role.Text, "text"),
                   (role.ButtonText, "text"), (role.Highlight, "accent"), (role.HighlightedText, "on_accent"), (role.PlaceholderText, "muted")):
        palette.setColor(r, QColor(ui[key]))
    app.setPalette(palette)
    app.setFont(QFont("Inter", 10))
    return app


def contacted():
    seen = pathlib.Path("/tmp/contacted.txt").read_text().split()
    return {a: seen.count(a) for a in sorted(set(seen))}


def bounty_space(rate):
    """The workspace of a bug bounty program, from its scope file."""
    plan = bounty.sort_out(bounty.read_text(SCOPE))
    check("The scope file gives the right targets", list(plan.targets) == ["northwind.test", "*.northwind.test"]
          and plan.exclude == ["payroll.northwind.test", "status.northwind.test"], f"{list(plan.targets)}, not {plan.exclude}")
    check("A private network in a program's scope is left out", [t for t, _ in plan.unclear] == ["10.77.0.8/29"], str(plan.unclear))
    program = bounty.Program("HackerOne", "Northwind Ltd", "https://hackerone.com/northwind-test")
    folder = bounty.begin(window.HOME, program, plan, plan.targets, HEADER, rate)
    # The company's public addresses are private ones here, so the test adds them the way a hunter would.
    path = folder / "scope.toml"
    path.write_text(path.read_text().replace('"*.northwind.test"]', '"*.northwind.test", "10.77.0.8/30", "10.77.0.12/31", "10.77.0.14"]').replace('exclude = [', 'exclude = ["10.77.0.66", '))
    return folder


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--results", type=pathlib.Path, default=pathlib.Path("results"))
    p.add_argument("--theme", default="dark")
    p.add_argument("--rate", type=int, default=400)
    p.add_argument("--minutes", type=float, default=20, help="how long the checks may take")
    p.add_argument("--explain", action="store_true")
    p.add_argument("--bounty", action="store_true")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    fake_company.start()
    there = subprocess.run(["grep", "-rhE", "--include=*.yaml", "^id: ", TEMPLATES], capture_output=True, text=True).stdout.split()
    check("Nuclei still has the checks for services without a login", set(OPEN) <= set(there), str(sorted(set(OPEN) - set(there))))
    app = themed(a.theme)

    def spin(until, seconds):
        end = time.time() + seconds
        while time.time() < end and not until():
            app.processEvents()
            time.sleep(.01)
        return until()

    def shot(name):
        spin(lambda: False, 1.2)
        w.grab().save(str(a.results / f"{name}.png"))

    def press(text):
        app.processEvents()     # a new panel shows its buttons first
        next(b for b in w.side.findChildren(QPushButton) if b.text() == text and b.isVisible()).click()

    def listed(*options):
        r = subprocess.run(["nuclei", "-tl", "-duc", "-nc", "-silent", "-t", program.TEMPLATES, *options], capture_output=True, text=True)
        files = [pathlib.Path(line) for line in r.stdout.splitlines() if line.endswith(".yaml")]
        return {next(t for t in (pathlib.Path(program.TEMPLATES) / f).read_text().splitlines() if t.startswith("id:"))[3:].strip() for f in files}

    unwanted = {t for t in pathlib.Path(program.LEFT_OUT).read_text().splitlines() if not t.startswith("#")}
    check("Every check that Valcon leaves out exists", unwanted == listed("-id", ",".join(unwanted)), str(unwanted - listed("-id", ",".join(unwanted))))
    for depth, options in recon.DEPTHS.items():
        chosen = listed(*program.harmless(), *program.elsewhere(), *options)
        check(f"No {depth} scan changes something", len(chosen) > 100 and not chosen & unwanted and set(OPEN) <= chosen, f"{len(chosen)} checks, {sorted(chosen & unwanted)}")
        lists = set(program.tries_a_list())
        alone = listed(*program.harmless(), *program.elsewhere(), *options, "-id", ",".join(lists))
        check(f"The checks that try a list are split off a {depth} scan", alone == chosen & lists and len(alone) > 20, f"{len(alone)} checks")

    folder = bounty_space(a.rate) if a.bounty else create("northwind", "Northwind Ltd", "Letter of 1 December 2026", "northwind.test *.northwind.test 10.77.0.8/29",
                   "payroll.northwind.test 10.77.0.66").folder
    w = window.Window()
    w.show()
    shot("1-clients")
    w.open(folder)
    w.go.click()
    check("Names are looked up", spin(w.waiting, 60), json.dumps(w.recon.done))
    check("Nothing is contacted before approval", contacted() == {}, json.dumps(contacted()))
    states = {n: h["state"] for n, h in w.recon.hosts.items()}
    check("A name on a private address is left out", states.get("intranet.northwind.test") == "private")
    check("The excluded name is left out", "payroll.northwind.test" in w.recon.left_out and "payroll.northwind.test" not in states)
    shot("2-approval")
    if a.bounty:
        check("The scan waits for a yes to the program's rules", not w.yes.isEnabled() and not w.allowed.isChecked())
        w.allowed.setChecked(True)
    w.rate.setValue(a.rate)
    w.approve()
    spin(lambda: w.runner is None or w.stage.key == "ports", 60)
    fake_company.answer(fake_company.NAMES | dict.fromkeys(["shop.northwind.test", "mail.northwind.test"], "10.77.0.66"))   # to an excluded one
    spin(lambda: w.runner is None or w.stage.key == "checks", 180)
    shot("3-scanning")
    started = time.time()
    ended = spin(lambda: w.runner is None, a.minutes * 60)
    if not ended:
        w.go.click()
        spin(lambda: w.runner is None, 15)
    r = w.recon
    check("Every step finishes", all(r.done.get(s.key) == "done" for s in window.STAGES),
          f"{json.dumps(r.done)}, checks took {time.time() - started:.0f} s")
    ports = {n: sorted(h["ports"], key=int) for n, h in r.hosts.items()}
    check("Open ports are found", ports["mail.northwind.test"] == ["22", "25"] and ports["dev.northwind.test"] == ["22", "8080"]
          and ports["cdn.northwind.test"] == ports["www.northwind.test"], json.dumps(ports))
    check("Services are named", r.hosts["mail.northwind.test"]["ports"]["22"].get("service") == "ssh"
          and r.hosts["dev.northwind.test"]["ports"]["8080"].get("title") == "Developer preview")
    found = {(i["host"].split(".")[0], i["at"].split("/", 3)[-1]) for i in r.issues}
    check("Both planted flaws are reported", ("shop", ".env") in found and ("dev", ".git/config") in found,
          "; ".join(f"{i['severity']}: {i['title']} at {i['at']}" for i in r.issues))
    check("A panel behind two redirects is reported", ("gateway", "ui/login") in found and r.hosts["gateway.northwind.test"]["ports"]["80"].get("inside") == "Kong Manager OSS",
          str(sorted(found)))
    seen = contacted()
    check("Excluded and private addresses are never contacted, also when names move there during the scan", "10.77.0.66" not in seen and "192.168.50.9" not in seen, json.dumps(seen))
    if a.bounty:
        check("The host with an excluded page is never contacted", "10.77.0.15" not in seen and "status.northwind.test" not in r.hosts, json.dumps(seen))
        asked = [line.split(" ", 1) for line in pathlib.Path("/tmp/requests.txt").read_text().splitlines()]
        with_header = [path for header, path in asked if header == HEADER.split(": ")[1]]
        without = [path for header, path in asked if header == "-"]
        check("Every web request has the program's header", {"/.env", "/", "/ui/login"} <= set(with_header) and not without,
              f"{len(with_header)} requests with it, {len(without)} without, for {sorted(set(without))}")
    w.pick("")
    shot("4-map")
    w.views.choose(1)
    shot("5-hosts")
    w.views.choose(0)

    if r.issues:
        issue = next((i for i in r.issues if i["at"].endswith(".env") and i["about"]), r.issues[0])
        w.pick_issue(issue["id"])
        if a.explain:
            press("Explain in plain language")
            began = time.time()
            spin(lambda: False, 1)
            check("Valcon AI explains the issue", spin(lambda: not w.explainer.isRunning(), 900) and "What to do" in w.words[issue["id"]],
                  f"{time.time() - began:.0f} s. {w.words[issue['id']]}")
        shot("6-issue")
        if a.bounty:        # the hunter writes to the program, and the PDF is one of the choices
            press("Write a report")
            shot("6-report")
            e = w.bounty.editor
            check("A lead becomes a draft that isn't ready", e.isVisible() and e.inputs["target"].text() == issue["at"] and bool(e.missing) and not e.go.isEnabled(), str(e.missing))
            e.close_it()
            w.pick_issue(issue["id"])
        w.confirm(issue)
        app.processEvents()
        shot("7-finding")
        form = {t.accessibleName(): t for t in w.side.findChildren(QPlainTextEdit) if t.accessibleName()}
        check("The form says how to repeat it", issue["at"] in form["How to repeat it"].toPlainText(), form["How to repeat it"].toPlainText())
        form["Why it matters"].setPlainText("Someone who gets into the network could read all orders.\nOthers may have read the file already.")
        form["How to fix it"].setPlainText("1. Remove the file from the web folder.\n2. Change every password in it.")
        for box in w.side.findChildren(QCheckBox):      # the same file, as other checks saw it
            box.setChecked(box.isVisible() and "/.env" in box.toolTip())
        press("Add it")
        check("One file is one finding", not [i for i in r.issues if i["host"] == issue["host"] and i["at"].endswith("/.env") and not i["reported"]])
        settings.save(settings.DEFAULTS | {"company": "Falcon Testing", "tester": "A. Tester", "contact": "tester@falcon.test"})
        opened = []
        w.open_file = opened.append
        w.report_button.click()
        if a.bounty:
            press("Make a PDF instead")
        app.processEvents()
        ticks = [b for b in w.side.findChildren(QCheckBox) if b.isVisible()]
        if ticks:       # the report names a file with passwords, so a person has to look first
            check("It asks to look at the report's lines first", not opened and ticks[0].text() == "I checked this")
            ticks[0].setChecked(True)
            press("Create PDF")
        shot("8-report")
        check("One click makes the report and opens it", opened == [folder / "report-1.pdf"], str(opened))
        pdf = folder / "report-1.pdf"
        text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
        check("The report holds the confirmed finding", issue["title"] in " ".join(text.split()) and "Falcon Testing" in text)
        check("The report hides the password that the server gave away", "lab-only-not-real" not in text and ("DB_PASSWORD=****" in text or "DB_PASSWORD" not in text))
        (a.results / "report.pdf").write_bytes(pdf.read_bytes())
    for name in ("scope.toml", "recon.json"):       # for ../../tests/recon_test.py
        (a.results / name).write_bytes((folder / name).read_bytes())
    w.close()
    (a.results / "results.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(f"{sum(c['passed'] for c in checks)} of {len(checks)} checks passed")
    sys.exit(not all(c["passed"] for c in checks))


main()
