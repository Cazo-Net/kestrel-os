#!/usr/bin/env python3
"""Check that the early start stops a device manager that missed Debian's request. Needs no root."""
import pathlib
import subprocess
import tempfile
import unittest

SCRIPT = (pathlib.Path(__file__).resolve().parents[1]
          / "common/includes/etc/initramfs-tools/scripts/init-bottom/valcon-udev")


class LeftOverDeviceManager(unittest.TestCase):
    def test_it_is_stopped_and_nothing_else_is(self):
        with tempfile.TemporaryDirectory() as folder:
            for name in ("systemd-udevd", "systemd-other"):
                program = pathlib.Path(folder, name)
                program.write_text("#!/bin/sh\nsleep 60\n")
                program.chmod(0o755)
            # Only processes of its own are in reach, never the device manager of this computer.
            running = subprocess.run(
                ["unshare", "--map-root-user", "--pid", "--fork", "--mount-proc", "sh", "-c",
                 '"$0/systemd-udevd" & "$0/systemd-other" & sleep 1; cat /proc/[0-9]*/comm; echo then; '
                 'sh "$1"; sleep 1; cat /proc/[0-9]*/comm', folder, SCRIPT],
                stdout=subprocess.PIPE, text=True, timeout=30).stdout
        before, _, after = running.partition("then\n")
        self.assertIn("systemd-udevd\n", before)
        self.assertNotIn("systemd-udevd\n", after)
        self.assertIn("systemd-other\n", after)

    def test_it_runs_after_debians_own_script(self):
        self.assertEqual(subprocess.check_output(["sh", SCRIPT, "prereqs"], text=True), "udev\n")
        self.assertTrue(SCRIPT.stat().st_mode & 0o111, "initramfs-tools leaves out scripts that can't run")


if __name__ == "__main__":
    unittest.main()
