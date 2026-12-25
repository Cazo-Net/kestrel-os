#!/usr/bin/env python3
"""Check the archives that collect-sources.py made.

usage: test_sources.py OUTPUT_DIR

Every line in SOURCES.txt must have its source in the archive it names. For a Debian source,
the .dsc file must be for that name and version, and every file it lists must be there with
the right checksum. Then it runs collect-sources.py on made-up packages without a source, to
check that it stops. That part needs no network.
"""
import contextlib
import hashlib
import importlib.util
import io
import pathlib
import re
import sys
import tarfile
import tempfile
from unittest import mock

script = pathlib.Path(__file__).resolve().parents[1] / "collect-sources.py"
spec = importlib.util.spec_from_file_location("collect_sources", script)
collect = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collect)


def check_archives(output):
    found = {}    # archive: {folder: {file: sha256}}
    descriptions = {}
    for line in (output / "SHA256SUMS").read_text().splitlines():
        digest, name = line.split("  ")
        assert collect.sha256(output / name) == digest, name
    for path in sorted(output.glob("*.tar")):
        with tarfile.open(path) as tar:
            for member in tar:
                _, folder, name = member.name.split("/")
                data = tar.extractfile(member).read()
                found.setdefault((path.name, folder), {})[name] = hashlib.sha256(data).hexdigest()
                if name.endswith(".dsc"):
                    descriptions[path.name, folder] = data.decode()
    listed = 0
    for line in (output / "SOURCES.txt").read_text().splitlines():
        if line.count(" | ") != 2:
            continue
        source, archive, _ = line.split(" | ")
        name, version = source.split(" ", 1)
        key = archive, f"{name}_{version.replace(':', '%3a')}"
        assert key in found, line
        listed += 1
        if key in descriptions:
            text = descriptions[key]
            assert re.search(rf"^Source: {re.escape(name)}$", text, re.M), line
            assert re.search(rf"^Version: {re.escape(version)}$", text, re.M), line
            sums = text.partition("Checksums-Sha256:")[2].split("\n")[1:]
            for entry in sums:
                if not entry.startswith(" "):
                    break
                digest, _, file = entry.split()
                assert found[key].get(file) == digest, f"{file} of {source}"
    assert listed == len(found), f"{len(found)} sources in the archives, {listed} in SOURCES.txt"
    print(f"PASS  {listed} sources, {len(descriptions)} of them checked against their Debian description")


def check_refusal():
    def attempt(package, *options):
        # Debian has a package with the name of the tool, in a version that ours could have one day.
        debian = {("grub2", "2"): [], ("shim", "1"): [], ("shim-signed", "1"): [], ("grub-efi-amd64-signed", "1"): [], ("gitleaks", "8.30.1-2"): []}
        with tempfile.TemporaryDirectory() as work, contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(collect, "read_image", return_value=([package], "20260101T000000Z", "2")), \
                mock.patch.object(collect, "read_suite", return_value=debian), \
                mock.patch.object(sys, "argv", ["collect", "x.iso", work, "--list", *options]):
            collect.main()

    maker = "CAZO NET <https://github.com/Cazo-Net/valcon-os>"
    made_up = {"Package": "gowitness", "Version": "3.2.2-2", "Maintainer": maker}
    for package in made_up, {"Package": "gitleaks", "Version": "8.30.1-2", "Maintainer": maker}:
        try:
            attempt(package)
        except SystemExit as stop:
            assert f"{package['Package']} (source" in str(stop)
        else:
            raise AssertionError("a package without a source was accepted")
    attempt({"Package": "gitleaks", "Version": "8.30.1-2", "Maintainer": "Debian Go Packaging Team <x@debian.org>"})     # Debian's own
    with tempfile.TemporaryDirectory() as folder:
        pathlib.Path(folder, "gowitness-3.2.2.tar.xz").write_bytes(b"source")
        attempt(made_up, "--add", folder)
        try:
            attempt({"Package": "gowit", "Version": "1", "Maintainer": maker}, "--add", folder)
        except SystemExit:
            pass
        else:
            raise AssertionError("another package's source was accepted")
    print("PASS  stops when a package has no source")


if len(sys.argv) != 2:
    sys.exit(__doc__)
check_refusal()
check_archives(pathlib.Path(sys.argv[1]))
