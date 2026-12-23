#!/usr/bin/env python3
"""Download the source of xwayland-satellite and of the libraries it is built from.

    fetch.py OUTPUT_DIR

Everything is pinned: the source by the checksum here, and each library by the one in the source's
Cargo.lock. The build itself then needs no network.
"""
import concurrent.futures
import hashlib
import io
import json
import sys
import tarfile
import time
import tomllib
import urllib.request
from pathlib import Path

VERSION = "0.8.3"
SOURCE = f"https://github.com/Supreeeme/xwayland-satellite/archive/refs/tags/v{VERSION}.tar.gz"
SHA256 = "8b32873d7d740143ce9efa3cfb43c17d0176b89d2e8ffaa497db709f154fc478"


def get(url, sha256):
    for wait in (2, 8, None):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "valcon-build"}), timeout=60) as r:
                data = r.read()
            break
        except OSError:
            if wait is None:
                raise
            time.sleep(wait)
    if hashlib.sha256(data).hexdigest() != sha256:
        sys.exit(f"{url} has another checksum than expected")
    return data


def unpack(data, folder):
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(folder, filter="data")


def crate(package, vendor):
    name, version, sha256 = package["name"], package["version"], package["checksum"]
    unpack(get(f"https://static.crates.io/crates/{name}/{name}-{version}.crate", sha256), vendor)
    (vendor / f"{name}-{version}/.cargo-checksum.json").write_text(json.dumps({"files": {}, "package": sha256}))


def main(out):
    out.mkdir(parents=True)
    unpack(get(SOURCE, SHA256), out)
    source = out / f"xwayland-satellite-{VERSION}"
    source.rename(out / "source")
    lock = tomllib.loads((out / "source/Cargo.lock").read_text())
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        list(pool.map(lambda p: crate(p, out / "vendor"), [p for p in lock["package"] if "checksum" in p]))
    (out / "source/.cargo").mkdir(exist_ok=True)
    with open(out / "source/.cargo/config.toml", "a") as f:
        f.write('\n[source.crates-io]\nreplace-with = "vendor"\n[source.vendor]\ndirectory = "../vendor"\n')


main(Path(sys.argv[1]))
