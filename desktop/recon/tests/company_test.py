#!/usr/bin/env python3
"""Scan a made-up company with the real tools, from the first click to the PDF.

Everything happens in a sealed container: it has no network, and the company exists only
inside it. Run it as root in Debian 13 with the packages in ../packages.list, Valcon's scan
tools, dnsmasq, iproute2, openssl and poppler-utils:

    docker run --rm --privileged --network none -v "$PWD/../../..:/src:ro" -v "$PWD/results:/results" \\
        IMAGE /src/desktop/recon/tests/company_test.py --results /results

It saves screenshots, the report and results.json. Exit status is 0 when every check passes.
Subfinder is replaced by a stand-in, because it needs the internet. With Valcon AI installed,
--explain also asks the model about one issue.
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
for part in ("ai", "recon"):
    tree = DESKTOP / part / f"includes/usr/lib/valcon-{part}"
    sys.path.insert(0, str(tree) if tree.is_dir() else f"/usr/lib/valcon-{part}")

import fake_company  # noqa: E402
from PySide6.QtGui import QColor, QFont, QPalette  # noqa: E402
from PySide6.QtWidgets import QApplication, QPlainTextEdit, QPushButton  # noqa: E402

from valcon_ai.cli import create  # noqa: E402
from valcon_recon import settings, window  # noqa: E402

checks = []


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


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--results", type=pathlib.Path, default=pathlib.Path("results"))
    p.add_argument("--theme", default="dark")
    p.add_argument("--rate", type=int, default=400)
    p.add_argument("--minutes", type=float, default=20, help="how long the checks may take")
    p.add_argument("--explain", action="store_true")
    a = p.parse_args()
    a.results.mkdir(parents=True, exist_ok=True)
    fake_company.start()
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
        next(b for b in w.side.findChildren(QPushButton) if b.text() == text and b.isVisible()).click()

    space = create("northwind", "Northwind Ltd", "Letter of 1 December 2026", "northwind.test *.northwind.test 10.77.0.8/29",
                   "payroll.northwind.test 10.77.0.66")
    w = window.Window()
    w.show()
    shot("1-clients")
    w.open(space.folder)
    w.go.click()
    check("Names are looked up", spin(w.waiting, 60), json.dumps(w.recon.done))
    check("Nothing is contacted before approval", contacted() == {}, json.dumps(contacted()))
    states = {n: h["state"] for n, h in w.recon.hosts.items()}
    check("A name on a private address is left out", states.get("intranet.northwind.test") == "private")
    check("The excluded name is left out", "payroll.northwind.test" in w.recon.left_out and "payroll.northwind.test" not in states)
    shot("2-approval")
    w.rate.setValue(a.rate)
    w.approve()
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
    seen = contacted()
    check("Excluded and private addresses are never contacted", "10.77.0.66" not in seen and "192.168.50.9" not in seen, json.dumps(seen))
    w.pick("")
    shot("4-map")
    w.views.button(1).click()
    shot("5-hosts")
    w.views.button(0).click()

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
        w.confirm(issue)
        app.processEvents()
        press("Add it")
        settings.save(settings.DEFAULTS | {"company": "Falcon Testing", "tester": "A. Tester", "contact": "tester@falcon.test"})
        w.show_report()
        app.processEvents()
        w.side.findChildren(QPlainTextEdit)[-1].setPlainText(
            "We tested Northwind's public systems. The shop shows its settings file, which holds a database password, to anyone. "
            "Remove the file and change that password first.")
        press("Create PDF")
        shot("7-report")
        pdf = space.folder / "report-1.pdf"
        text = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True).stdout
        check("The report holds the confirmed finding", issue["title"] in " ".join(text.split()) and "Falcon Testing" in text)
        (a.results / "report.pdf").write_bytes(pdf.read_bytes())
    for name in ("scope.toml", "recon.json"):       # for ../../tests/recon_test.py
        (a.results / name).write_bytes((space.folder / name).read_bytes())
    w.close()
    (a.results / "results.json").write_text(json.dumps(checks, indent=2) + "\n")
    print(f"{sum(c['passed'] for c in checks)} of {len(checks)} checks passed")
    sys.exit(not all(c["passed"] for c in checks))


main()
