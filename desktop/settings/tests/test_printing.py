#!/usr/bin/env python3
"""What the user is told while something is printed. Needs no printer and no CUPS."""
import pathlib
import subprocess
import sys
import tempfile
import types
import unittest
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
PROGRAM = HERE.parents[1] / "includes/usr/lib/valcon-settings"
PROGRAM = PROGRAM if PROGRAM.exists() else pathlib.Path("/usr/lib/valcon-settings")
sys.path.insert(0, str(PROGRAM))
sys.dont_write_bytecode = True
import printing  # noqa: E402

spec = spec_from_loader("print_tell", SourceFileLoader("print_tell", str(PROGRAM / "print-tell")))
print_tell = module_from_spec(spec)
spec.loader.exec_module(print_tell)


def printer(message="Printing.", *reasons, state=4):
    return {"printer-info": "My Printer", "printer-state": state, "printer-state-message": message, "printer-state-reasons": reasons or ["none"]}


JOB = (7, "Letter", "P", True)


class Tell(unittest.TestCase):
    def told(self, *looks):
        with mock.patch.object(print_tell, "look", side_effect=looks), mock.patch.object(print_tell, "tell") as tell, \
                mock.patch.object(print_tell.time, "sleep"):
            print_tell.watch()
        return [call.args for call in tell.call_args_list]

    def test_trouble_that_lasts_is_told_once(self):
        empty = {"P": printer("Printing.", "media-empty-warning")}, [JOB], set()
        done = {"P": printer("")}, [], set()
        self.assertEqual(self.told(empty, empty, empty, done), [("My Printer", "Out of paper.", "Letter waits for it.")])
        fine = {"P": printer()}, [JOB], set()
        self.assertEqual(len(self.told(empty, empty, fine, empty, empty, done)), 2)

    def test_a_printer_that_wakes_up_or_runs_low_is_no_news(self):
        silent = {"P": printer("The printer may not exist or is unavailable at this time.")}, [JOB], set()
        low = {"P": printer("Printing.", "toner-low-warning")}, [JOB], set()
        self.assertEqual(self.told(silent, low, low, ({"P": printer("")}, [], set())), [])

    def test_a_refused_page(self):
        after = {"P": printer("")}, [], {"P", "Other"}
        self.assertEqual([told[1] for told in self.told(({"P": printer()}, [JOB], {"Other"}), after)], [printing.REFUSED])
        self.assertEqual(self.told(after), [])   # from an earlier day

    def test_a_title_is_not_read_as_html(self):
        with mock.patch.object(print_tell.subprocess, "Popen") as start:
            print_tell.tell("P", "Out of paper.", "<img src=x> waits for it.")
        self.assertEqual(start.call_args.args[0][-1], "&lt;img src=x&gt; waits for it.")

    def test_a_title_is_not_read_as_an_option(self):
        with mock.patch.object(print_tell.subprocess, "Popen") as start:
            print_tell.tell("P", "Out of paper.", "- list waits for it.")
        self.assertEqual(start.call_args.args[0][-3:], ["--", "P: Out of paper.", "- list waits for it."])

    def test_a_printer_that_is_off_is_asked_less_and_less(self):
        off = {"P": printer("The printer may not exist or is unavailable at this time.")}, [JOB], set()
        empty = {"P": printer("Printing.", "media-empty-warning")}, [JOB], set()
        with mock.patch.object(print_tell, "look", side_effect=[off] * 7 + [empty, empty, ({}, [], set())]), \
                mock.patch.object(print_tell, "tell") as tell, mock.patch.object(print_tell.time, "sleep") as sleep:
            print_tell.watch()
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [5, 10, 20, 40, 60, 60, 60, 5, 10])
        self.assertEqual([call.args[1] for call in tell.call_args_list], [printing.SILENT, "Out of paper."])


class Look(unittest.TestCase):
    def test_who_stopped_a_page(self):
        """The user who takes a page out of the list knows it. A printer that stops one has to be told."""
        def job(state, message=""):
            return {"job-state": state, "job-printer-uri": "ipp://localhost/printers/P", "job-printer-state-message": message}
        server = mock.Mock(**{"getPrinters.return_value": {"P": {}}, "getPrinterAttributes.return_value": {"printer-is-temporary": False}})
        cups = types.SimpleNamespace(Connection=lambda: server, IPPError=OSError, IPP_JOB_ABORTED=8, IPP_JOB_PROCESSING=5)
        for done, refused in (({4: job(9)}, set()), ({4: job(7)}, set()), ({4: job(8)}, {"P"}), ({4: job(7, "Print job canceled at printer.")}, {"P"}),
                              ({5: job(9), 4: job(8)}, set())):
            server.getJobs.side_effect = lambda which="not-completed", done=done, **_how: done if which == "completed" else {6: job(5)}
            with mock.patch.dict(sys.modules, cups=cups):
                known, waiting, found = printing.look()
            self.assertEqual((waiting, found), ([(6, "Untitled", "P", True)], refused))


class Watch(unittest.TestCase):
    def test_old_news_starts_nothing(self):
        with tempfile.TemporaryDirectory() as place:
            place = pathlib.Path(place)
            (place / "dbus-monitor").write_text("#!/bin/sh\nnow=$(date +%s)\n"
                                                'for when in $now $now $now $((now + 9)); do echo "signal time=$when.5 sender=:1.4"; echo \'   string "x"\'; done\n')
            (place / "tell").write_text(f"#!/bin/sh\necho told >> {place}/log\n")
            for name in ("dbus-monitor", "tell"):
                (place / name).chmod(0o755)
            script = (PROGRAM / "print-watch").read_text().replace("/usr/lib/valcon-settings/print-tell", str(place / "tell"))
            subprocess.run(["sh", "-c", script], env={"PATH": f"{place}:/usr/bin:/bin"}, check=True, timeout=20)
            self.assertEqual((place / "log").read_text().count("told"), 2)

    def test_a_clock_that_was_set_back(self):
        with tempfile.TemporaryDirectory() as place:
            place = pathlib.Path(place)
            (place / "dbus-monitor").write_text('#!/bin/sh\nnow=$(/bin/date +%s)\necho "signal time=$((now + 90000)).5"\nsleep 1\necho "signal time=$((now + 1)).5"\n')
            (place / "date").write_text(f"#!/bin/sh\n[ -e {place}/wrong ] || {{ touch {place}/wrong; exec /bin/date -d tomorrow +%s; }}\nexec /bin/date +%s\n")
            (place / "tell").write_text(f"#!/bin/sh\necho told >> {place}/log\n")
            for name in ("dbus-monitor", "date", "tell"):
                (place / name).chmod(0o755)
            script = (PROGRAM / "print-watch").read_text().replace("/usr/lib/valcon-settings/print-tell", str(place / "tell"))
            subprocess.run(["sh", "-c", script], env={"PATH": f"{place}:/usr/bin:/bin"}, check=True, timeout=20)
            self.assertEqual((place / "log").read_text().count("told"), 2)


if __name__ == "__main__":
    unittest.main()
