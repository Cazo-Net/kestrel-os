#!/usr/bin/env python3
"""RAR archives, the way Ark opens them. Needs the packages unar and libarchive13t64, and unar from this folder."""
import base64
import pathlib
import subprocess
import tempfile
import unittest

UNAR = "/usr/local/bin/unar"
# test_read_format_rar5_solid.rar from libarchive's own tests. Debian's unar can't extract it.
SOLID = base64.b64decode("""
UmFyIRoHAQAJ78hvCwEFBwQGAQGAgIAA5TdjDCYCAwunAwSwCaSDAs1wynyAHQEIdGVzdC5iaW4KAxOLV6xb+BitHs01owEodlVWQfRgWNsMfHGMGDHx
xiyyxjGWTGDBZZZZDHxsssmMYskJ8ZCSST4yEhJJJISfOSSSEISSQhCSSQkkhCEvfnvmvfNaSlc5nqnT7me2XOjL3N9v7m97810a5zfXrl+/zvlq1rVa
6df3Oct+a8/ebrdvo3u5W9/4ZoAEABANSlwHzz9fn7/b6fP4/D3+72+z1en0efzeXyeLw9/vdzt9rs9jr9XqdLo8/nc3mcvlcnkcbicLg8Dfb3ebvdbn
cbfbbTZ7LYa/XazVanUafTaXSaLQ6DPZzN5nMV2Xy2VylVU1GTyOPx2MpqWko8XicRhsLhJ+enZybmpnAX+/Xy9Xm73a6XO5XG3222SCoUa+yogW3hbb
de0swbc8IjZlzQJhCQzSUcGW0JJtLIxSrP0XCT1Vq/flrHkjIlJW4pW4FLyRYKTKilCp7qVbKlo7wWxli397LoX0vHLl9ZgpSZKgmiq5stXOFxZ0vBPE
9nywNAVZQltcOXWoi/GKLB0ZZ2kLh0peumKYxpZqnLj5AvlkioagtbUl3aoparLP1hdOtKTriMzcbuknAgMLgQEEgCCkgwLGshN+wB0BCXRlc3QxLmJp
bgoDE2dfrFsaWp4QRmJ+aABABADVGzBJC0+9ne/6RJBbxBbbr2oJg254RGzLmgTAEhmko4MtoSTaWRjG/BHxpLn6A2kojZlzQJfCQzSUcGW0JJtLIxje
gj40lz1AbSURsy5oEvBIZpKODLaEk2lkYpTvhdljrlxu+Wuxb3V2EX64vXy4r3i4o3X/rjPwrqeSBCcCAwuYAASAIKSDAsuvZvHAHQEJdGVzdDIuYmlu
CgMTel+sWy1UcxdGCRVoAEAEANbPj+/xgYzU/lO+I/x/M/Bo7yzjJwIDC6kABIAgpIMC2SOxn8AdAQl0ZXN0My5iaW4KAxN+X6xb0D0AA0Y6JmgAQAQA
4TPj+sIf382Nq2gcSCNYAcSCNYAcSCNYAb5TviP8fzPwGKwj+ScCAwuYAASAIKSDAtQ+xBDAHQEJdGVzdDQuYmluCgMTgV+sW6EmHRJFChVoAEAEAOCz
4/ojAxmx/Kd8R/j+Z+Dn4U6XJwIDC64ABIAgpIMC8lXRucAdAQl0ZXN0NS5iaW4KAxNcZ6xbG9RFEEQ1K2gAQAQA4DPj+saf395GaEuH2oQzQIMPtQhm
fP4fahDM8ew/4U74j/H8z8BtS83NJwIDC5gABIAgpIMC/0ikNsAdAQl0ZXN0Ni5iaW4KAxNfZ6xbO4/UF0UKFWgAQAQA37Pj+iMDGbH8p3xH+P5n4B13
VlEDBQQA
""")
SIZES = {"test.bin": 1200, **{f"test{number}.bin": 4096 for number in range(1, 7)}}


class Unar(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.archive, self.out = pathlib.Path(folder.name, "a [1].rar"), pathlib.Path(folder.name, "out")
        self.out.mkdir()
        self.archive.write_bytes(SOLID)

    def unar(self, *wanted):
        done = subprocess.run([UNAR, "-D", self.archive, *wanted], cwd=self.out, capture_output=True, text=True)
        return done, {path.name: path.stat().st_size for path in self.out.iterdir()}

    def test_second_try(self):
        done, found = self.unar()
        self.assertEqual((done.returncode, done.stdout, found), (0, "", SIZES))

    def test_one_file(self):
        done, found = self.unar("test2.bin")
        self.assertEqual((done.returncode, found), (0, {"test2.bin": 4096}))

    def test_a_broken_archive_is_still_an_error(self):
        for size in range(100, len(SOLID) - 4, 25):
            with self.subTest(size=size):
                self.archive.write_bytes(SOLID[:size])
                done, _ = self.unar()
                self.assertNotEqual(done.returncode, 0)
                self.assertIn("ailed!", done.stdout)


if __name__ == "__main__":
    unittest.main()
