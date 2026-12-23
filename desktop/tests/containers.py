#!/usr/bin/env python3
"""Run an add-on's tests, each in its own throwaway Debian 13 container, four at a time.

The containers have Valcon's two kernels, a boot loader and the packages that Valcon's image gets for the add-ons.
APT_PROXY is an optional HTTP proxy that keeps packages, so that each is downloaded once.
"""
import argparse
import concurrent.futures
import os
import pathlib
import re
import subprocess
import sys
import tempfile

DESKTOP = pathlib.Path(__file__).resolve().parent.parent
PARTS = ("apps", "graphics", "gaming")  # the add-ons and the code they share
PROXY = os.environ.get("APT_PROXY", "")
IMAGE = "valcon-addon-test"
DOCKERFILE = """
FROM debian:trixie
ARG APT_PROXY PACKAGES
COPY archives/valcon-linux.pref /etc/apt/preferences.d/
COPY hooks/0510-valcon-older-linux.hook.chroot /tmp/older-linux
RUN [ -z "$APT_PROXY" ] || echo "Acquire::http::Proxy \\"$APT_PROXY\\";" > /etc/apt/apt.conf.d/99proxy; \
    echo 'APT::Install-Recommends "false";' > /etc/apt/apt.conf.d/50valcon; \
    echo force-unsafe-io > /etc/dpkg/dpkg.cfg.d/fast; \
    sed -n '/^Suites: trixie /,/^$/p' /etc/apt/sources.list.d/debian.sources | sed '1s/.*/Types: deb\\nURIs: http:\\/\\/deb.debian.org\\/debian\\nSuites: trixie-backports/' \
        > /etc/apt/sources.list.d/backports.sources; \
    apt-get update && apt-get install -y systemd-sysv dbus-user-session procps cron fontconfig linux-image-amd64 grub2-common $PACKAGES && \
    sh /tmp/older-linux && \
    useradd --create-home worker && echo secret > /home/worker/client.txt && chmod 644 /home/worker/client.txt
"""
# A proxy that keeps packages can't look into https. Signatures and checksums are still checked.
PLAIN = "sed -i s,https://,http://, /usr/share/valcon-graphics/*.sources /usr/share/valcon-graphics/*.list && " if PROXY else ""


def build():
    packages = " ".join(re.sub("#.*", "", (DESKTOP / part / "packages.list").read_text()) for part in PARTS).split()
    subprocess.run(["docker", "build", "-q", "-t", IMAGE, "--network", "host", "--build-arg", f"APT_PROXY={PROXY}",
                    "--build-arg", f"PACKAGES={' '.join(packages)}", "-f", "-", DESKTOP / "common"], input=DOCKERFILE, text=True, check=True,
                   stdout=subprocess.DEVNULL)


def run(part, test, logs):
    copy = " ".join(f"/desktop/{name}/includes/." for name in PARTS)
    log = logs / f"{test}.log"
    with log.open("w") as file:
        failed = subprocess.run(
            ["docker", "run", "--rm", "--network", "host", "-e", f"http_proxy={PROXY}", "-e", "no_proxy=127.0.0.1", "-v", f"{DESKTOP}:/desktop:ro", IMAGE, "sh", "-c",
             f"cp -r {copy} / && install -D /desktop/desktops/kde/includes/usr/lib/valcon/surface.py /usr/lib/valcon/surface.py && "
             f"{PLAIN}exec python3 -B /desktop/{part}/tests/test_{part}.py -v -k '*.{test}'"],
            stdout=file, stderr=subprocess.STDOUT).returncode
    print(f"FAIL {test}, see {log}" if failed else f"PASS {test}", flush=True)
    return failed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=PARTS[1:])
    parser.add_argument("tests", nargs="*", help="only these tests")
    args = parser.parse_args()
    tests = args.tests or re.findall(r"^    def (test_\w+)", (DESKTOP / args.part / f"tests/test_{args.part}.py").read_text(), re.M)
    build()
    logs = pathlib.Path(tempfile.mkdtemp())
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        return any(list(pool.map(lambda test: run(args.part, test, logs), tests)))  # a list, so that all of them run


if __name__ == "__main__":
    sys.exit(main())
