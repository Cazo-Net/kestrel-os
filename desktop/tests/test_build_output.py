"""Exercise the end of build.sh without a chroot, network, or root privileges."""
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import unittest


BUILD = (Path(__file__).resolve().parents[1] / "build.sh").read_text()
TAIL = BUILD[BUILD.index('cp "$here/finish-apt.sh"'):]
HARNESS = r'''
set -eu
here=$PWD
top=$PWD
out=$PWD/out
work=$out/work
version=example
desktop=kde
snapshot=
SOURCE_DATE_EPOCH=1
git() { echo example; }
in_builder() {
    echo "building"
    echo "diagnostic" >&2
    if [ "$1" = "" ]; then return 2; fi
    case $FAKE_IMAGE in
        full) printf image > "$work/valcon-desktop-amd64.hybrid.iso" ;;
        different) printf different > "$work/valcon-desktop-amd64.hybrid.iso" ;;
        empty) : > "$work/valcon-desktop-amd64.hybrid.iso" ;;
        large) truncate -s 8589934592 "$work/valcon-desktop-amd64.hybrid.iso" ;;
    esac
    return "$FAKE_STATUS"
}
'''


class BuildOutput(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.out = self.root / "out"
        self.work = self.out / "work"
        self.work.mkdir(parents=True)
        (self.root / "finish-apt.sh").touch()
        self.iso = self.out / "valcon-desktop-example-amd64.iso"
        self.digest = self.iso.with_suffix(".iso.sha256")
        self.record = self.out / "built-from.txt"

    def build(self, image="full", status=0):
        return subprocess.run(["/bin/sh", "-c", HARNESS + TAIL], cwd=self.root,
                              env=dict(os.environ, FAKE_IMAGE=image, FAKE_STATUS=str(status)),
                              capture_output=True, text=True, timeout=10)

    def rejected(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout)
        for path in (self.iso, self.digest, self.record):
            self.assertFalse(path.exists(), path)

    def test_success(self):
        result = self.build()
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.iso.read_bytes(), b"image")
        expected = hashlib.sha256(b"image").hexdigest() + "  " + self.iso.name
        self.assertEqual(self.digest.read_text().strip(), expected)
        self.assertIn(expected, self.record.read_text())
        self.assertIn("diagnostic", result.stdout)

    def test_failure_after_iso(self):
        self.rejected(self.build(status=17))
        self.assertIn("diagnostic", (self.out / "build.log").read_text())

    def test_no_image(self):
        self.rejected(self.build("none"))

    def test_stale_image(self):
        (self.work / "valcon-desktop-amd64.hybrid.iso").write_bytes(b"stale")
        self.rejected(self.build("none"))

    def test_stale_ready_image(self):
        (self.work / "valcon-desktop-amd64.ready").write_bytes(b"stale")
        self.rejected(self.build("none"))

    def test_empty_image(self):
        self.rejected(self.build("empty"))

    def test_size_boundary(self):
        self.rejected(self.build("large"))

    def test_logging_failure(self):
        (self.out / "build.log").mkdir()
        self.rejected(self.build())

    def test_failed_retry_preserves_good_output(self):
        self.assertEqual(self.build().returncode, 0)
        before = {p: p.read_bytes() for p in (self.iso, self.digest, self.record)}
        self.assertNotEqual(self.build("different", status=17).returncode, 0)
        for path, content in before.items():
            self.assertEqual(path.read_bytes(), content)


if __name__ == "__main__":
    unittest.main()
