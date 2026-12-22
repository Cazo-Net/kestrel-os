#!/usr/bin/env python3
"""Copy a folder to the bucket. Files that apt reads first are copied last.

usage: upload.py FOLDER PREFIX     for example: upload.py output-repo/apt apt

Takes the bucket's settings from the environment, as ../app.py does. Nothing is deleted
from the bucket, so a computer in the middle of an update still finds the older files.
"""
import pathlib
import sys
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import os

from app import Bucket

INDEXES = {"Packages", "Packages.gz", "Packages.xz", "Release", "Release.gpg", "InRelease"}


def order(path):
    """Packages, then indexes by checksum, then plain indexes, then the signed summary."""
    if path.name in ("Release", "Release.gpg", "InRelease"):
        return 3
    return 2 if path.name in INDEXES else 1 if "by-hash" in path.parts else 0


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    folder, prefix = pathlib.Path(sys.argv[1]), sys.argv[2].strip("/")
    bucket = Bucket(os.environ)
    for path in sorted((p for p in folder.rglob("*") if p.is_file()), key=lambda p: (order(p), str(p))):
        key = f"{prefix}/{path.relative_to(folder).as_posix()}"
        with path.open("rb") as body:
            request = urllib.request.Request(bucket.link("PUT", key), data=body, method="PUT", headers={
                "Content-Length": str(path.stat().st_size), "Content-Type": "application/octet-stream"})
            with urllib.request.urlopen(request, timeout=600):
                print("uploaded", key)


if __name__ == "__main__":
    main()
