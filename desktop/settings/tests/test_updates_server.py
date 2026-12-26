#!/usr/bin/env python3
"""Updates against a server that fails, with the real apt and dpkg. It CHANGES THE SYSTEM it runs on: use a throwaway one.

  tests/checks/run.py test_updates_server              in a container, as every pull request does
  sudo python3 test_updates_server.py --throwaway      elsewhere, as root; no network is needed

It makes twelve small packages, serves their next version from this computer, and lets Settings' own
installer (the admin program) get them while the server drops requests, cuts connections, answers with errors, is
gone, or has a newer list. Each case starts from version 1 and must end with every package on the newest version,
or with nothing changed and plain words. About two minutes.
"""
import hashlib
import http.server
import os
import pathlib
import re
import runpy
import shutil
import socket
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
from unittest import mock

HERE = pathlib.Path(__file__).resolve()
ADMIN = HERE.parents[1] / "includes/usr/lib/valcon-settings/admin"
ADMIN = ADMIN if ADMIN.exists() else pathlib.Path("/usr/lib/valcon-settings/admin")
SETTING = HERE.parents[1] / "includes/etc/apt/apt.conf.d/51valcon-downloads"
NAMES = [f"valcon-lab-{number:02}" for number in range(1, 13)]
RAW = re.compile(r"\bE: |apt-get|--fix-missing|\[IP|https?://|dpkg|Err:")     # words of apt that the owner must never read
PORT = 8765


class Server(http.server.ThreadingHTTPServer):
    daemon_threads, allow_reuse_address = True, True
    fault, seen, lock = "", {}, threading.Lock()

    def count(self, path):
        with self.lock:
            self.seen[path] = self.seen.get(path, 0) + 1
            return self.seen[path]


class Answer(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *_words):
        pass

    def more_waits(self):
        """Has the next request arrived already?"""
        time.sleep(0.05)
        self.connection.settimeout(0)     # only look
        try:
            return bool(self.rfile.peek(1))
        except OSError:
            return False
        finally:
            self.connection.settimeout(None)

    def do_GET(self):
        fault, file = self.server.fault, pathlib.Path(self.server.folder, self.path.lstrip("/"))
        package = self.path.endswith(".deb")
        time_asked = self.server.count(self.path)
        if fault == "dropped requests":
            # As the network in front of Valcon's server does (Railway, December 2026): of requests that arrive together on one
            # connection, the first gets its answer and each of the others "400 Bad Request". apt takes that as final.
            time.sleep(0.2)     # as far away as a real server: apt sends several requests at once only while it waits for an answer
            refused, self.together = getattr(self, "together", False), self.more_waits()
            if refused:
                return self.send_error(400)
        if not file.is_file():
            return self.send_error(404)
        data = file.read_bytes()
        if fault == "busy server" and package and time_asked <= 2:
            return self.send_error(503)
        if fault == "always broken" and self.path.endswith("03_2_all.deb"):
            return self.send_error(500)
        if fault == "wrong content" and package and time_asked == 1:
            data = data[:-9] + b"corrupted"
        first, _, last = self.headers.get("Range", "").removeprefix("bytes=").partition("-")
        start = int(first) if first.isdigit() and not last and self.headers.get("If-Range") else 0
        self.send_response(206 if start else 200)
        self.send_header("Content-Length", str(len(data) - start))
        self.send_header("Last-Modified", self.date_time_string(file.stat().st_mtime))
        if start:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.end_headers()
        if fault == "cut connection" and package and time_asked == 1:
            self.wfile.write(data[start:start + len(data) // 2])
            self.wfile.flush()
            self.close_connection = True     # in the middle of the file, without a goodbye
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
            return
        self.wfile.write(data[start:])


def sh(*command, check=True, **more):
    return subprocess.run(command, check=check, capture_output=True, text=True, **more)


def package(folder, name, version, script=""):
    root = pathlib.Path(folder, f"{name}_{version}")
    (root / "DEBIAN").mkdir(parents=True)
    (root / "usr/share" / name).mkdir(parents=True)
    (root / "usr/share" / name / "data").write_bytes(os.urandom(150_000))
    (root / "DEBIAN/control").write_text(f"Package: {name}\nVersion: {version}\nArchitecture: all\nMaintainer: Valcon test <test@localhost>\n"
                                         "Description: made by test_updates_server.py\n")
    if script:
        (root / "DEBIAN/postinst").write_text(script)
        (root / "DEBIAN/postinst").chmod(0o755)
    sh("dpkg-deb", "--root-owner-group", "-Znone", "--build", str(root), f"{folder}/{name}_{version}_all.deb")
    shutil.rmtree(root)
    return f"{folder}/{name}_{version}_all.deb"


def serve(folder, version, **scripts):
    """Put this version of every package on the server, and nothing else."""
    for old in pathlib.Path(folder).glob("*"):
        old.unlink()
    entries = []
    for name in NAMES:
        deb = pathlib.Path(package(folder, name, version, scripts.get(name[-2:], "")))
        entries.append(f"{sh('dpkg-deb', '-f', str(deb)).stdout}Filename: ./{deb.name}\nSize: {deb.stat().st_size}\n"
                       f"SHA256: {hashlib.sha256(deb.read_bytes()).hexdigest()}\n")
    packages = "\n".join(entries).encode()
    pathlib.Path(folder, "Packages").write_bytes(packages)
    pathlib.Path(folder, "Release").write_text(f"Date: {time.strftime('%a, %d %b %Y %H:%M:%S UTC', time.gmtime())}\nSHA256:\n"
                                               f" {hashlib.sha256(packages).hexdigest()} {len(packages)} Packages\n")


def installed():
    said = sh("dpkg-query", "-W", "-f", "${Package} ${Version} ${db:Status-Abbrev}\n", *NAMES, check=False).stdout
    return {line.split()[0][-2:]: " ".join(line.split()[1:]) for line in said.splitlines()}


def start_over(folder):
    """Version 1 of everything is installed, the server has version 2, and this computer knows it."""
    sh("dpkg", "--purge", "--force-all", *NAMES, check=False)
    sh("apt-get", "clean")
    serve(folder, 1)
    sh("dpkg", "-i", *map(str, sorted(pathlib.Path(folder).glob("*.deb"))))
    serve(folder, 2)
    sh("apt-get", "-q", "update")


def main():
    if os.geteuid() or sys.argv[1:] != ["--throwaway"] and not os.path.exists("/.dockerenv"):
        sys.exit(__doc__)
    work = tempfile.mkdtemp(prefix="updates-lab-")
    folder = f"{work}/server"
    os.mkdir(folder)
    os.chmod(work, 0o755)
    # Only this server, with the settings that an image has.
    for kind in ("sources.list.d", "preferences.d"):
        shutil.move(f"/etc/apt/{kind}", f"{work}/{kind}")
        os.mkdir(f"/etc/apt/{kind}")
    pathlib.Path("/etc/apt/sources.list").write_text("")
    pathlib.Path("/etc/apt/sources.list.d/lab.list").write_text(f"deb [trusted=yes] https://127.0.0.1:{PORT}/ ./\n")
    shutil.copy(SETTING, "/etc/apt/apt.conf.d/51valcon-downloads")
    pathlib.Path("/etc/apt/apt.conf.d/docker-clean").unlink(missing_ok=True)     # Docker's images delete downloaded packages after each step
    # Encrypted as the real server is: apt takes a connection that ends without a goodbye as an error there.
    sh("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2", "-subj", "/CN=updates-lab", "-addext", "subjectAltName=IP:127.0.0.1",
       "-keyout", f"{work}/key.pem", "-out", f"{work}/certificate.pem")
    pathlib.Path("/etc/apt/apt.conf.d/99updates-lab").write_text(
        f'Acquire::https::Proxy "false";\nAcquire::https::CAInfo "{work}/certificate.pem";\nAcquire::By-Hash "no";\nAcquire::Languages "none";\n'
        'APT::Periodic::Unattended-Upgrade "1";\n')
    Server.folder = folder
    secure = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    secure.load_cert_chain(f"{work}/certificate.pem", f"{work}/key.pem")
    servers = []

    def start():
        server = Server(("127.0.0.1", PORT), Answer)
        server.socket = secure.wrap_socket(server.socket, server_side=True)
        threading.Thread(target=lambda: (server.serve_forever(), server.server_close()), daemon=True).start()
        servers.append(server)
    start()
    with mock.patch.dict(os.environ):
        admin = runpy.run_path(str(ADMIN))
    log = pathlib.Path(work, "updates.log")
    folder_ready = f"{work}/ready"
    admin["updates"].__globals__.update(PAUSES=(1, 1, 2), LOG=log, OLDER_LINUX="/none", READY=pathlib.Path(folder_ready))
    results = []

    def update(what="install"):
        """What the owner reads after "Install all", or "" when it worked."""
        try:
            admin["updates"](what)
        except SystemExit as end:
            return str(end.code)
        return ""

    def case(title, fault="", before=None, want=2, words="", after=None):
        start_over(folder)
        if before:
            before()
        Server.fault, Server.seen = fault, {}
        log.unlink(missing_ok=True)
        said = update()
        Server.fault = ""
        now = installed()
        good = set(now.values()) == {f"{want} ii"} and len(now) == len(NAMES)
        problems = [] if good else [f"installed: {sorted(set(now.values()))}"]
        if bool(re.search(words, said)) is False or bool(words) != bool(said):
            problems.append(f"said: {said!r}")
        if RAW.search(said):
            problems.append("apt's own words reached the owner")
        problems += after() if after else []
        results.append((title, problems))
        print(f"{'ok  ' if not problems else 'FAIL'} {title}" + "".join(f"\n       {problem}" for problem in problems), flush=True)

    # The control: without Valcon's setting, apt alone loses downloads on such a network. Otherwise this test proves nothing.
    start_over(folder)
    Server.fault = "dropped requests"
    alone = sh("apt-get", "-q", "-y", "-d", "-o", "Acquire::http::Pipeline-Depth=10", "upgrade", check=False)
    got = len(list(pathlib.Path("/var/cache/apt/archives").glob("valcon-lab-*.deb")))
    Server.fault = ""
    lost = [] if alone.returncode and got < len(NAMES) else [f"apt alone got all {got} packages, so the server's fault is not the real one"]
    results.append(("control", lost))
    print(f"{'ok  ' if not lost else 'FAIL'} control: apt alone gets {got} of {len(NAMES)} packages when requests are dropped", flush=True)

    case("a server without faults")
    case("requests that arrive together are dropped", "dropped requests")
    case("the server is busy at first (503)", "busy server")
    case("every connection is cut in the middle of a file", "cut connection")
    case("every file arrives damaged the first time", "wrong content")
    case("this computer's list is older than the server", before=lambda: serve(folder, 3), want=3)

    def held():
        holder = subprocess.Popen([sys.executable, "-c", "import fcntl, time\nlock = open('/var/lib/dpkg/lock-frontend', 'w')\n"
                                   "fcntl.lockf(lock, fcntl.LOCK_EX)\nprint(flush=True)\ntime.sleep(12)"], stdout=subprocess.PIPE)
        holder.stdout.readline()
    case("another program is installing something for 12 seconds", before=held)

    def unpacked():
        sh("dpkg", "--unpack", f"{folder}/{NAMES[4]}_2_all.deb")     # as after a power cut: unpacked, not set up
    case("an install was cut off earlier", before=unpacked)

    def damaged():
        sh("apt-get", "-q", "-y", "-d", "upgrade")
        file = pathlib.Path(f"/var/cache/apt/archives/{NAMES[8]}_2_all.deb")
        file.write_bytes(os.urandom(file.stat().st_size))     # as after a power cut: the right size, the wrong content
    case("a downloaded file was damaged on the disk", before=damaged)

    flag = f"{work}/once"
    fails_once = f"#!/bin/sh\n[ -e {flag} ] || {{ touch {flag}; exit 1; }}\n"
    case("one package fails while it is set up, the first time", before=lambda: serve(folder, 2, **{"07": fails_once}))

    def nothing_changed():
        return [] if "Failed to fetch" in log.read_text() else ["apt's own words are not kept for the problem report"]
    case("one file stays broken on the server", "always broken", want=1, words="^The update server did not send everything.*Nothing was changed", after=nothing_changed)

    def gone():
        servers.pop().shutdown()
    case("the server is gone", before=gone, want=1, words="^The update server did not send everything.*Nothing was changed")

    def ours_fails(title, uri, words):
        """Only Valcon's own source fails. Debian's part is checked and installs all the same."""
        start_over(folder)
        serve(folder, 3)
        source = pathlib.Path("/etc/apt/sources.list.d/valcon.sources")
        source.write_text(f"Types: deb\nURIs: {uri}\nSuites: ./\nTrusted: yes\n")
        log.unlink(missing_ok=True)
        code, listed = update("check"), sh("apt", "list", "--upgradable").stdout
        problems = [] if code == "3" else [f"the check ended with {code!r}"]
        problems += [] if listed.count(" 3 all") == len(NAMES) else ["the check did not find the other updates"]
        problems += [] if words in log.read_text() else [f"it failed for another reason: {log.read_text()}"]
        problems += [f"the install said {said!r}"] if (said := update()) else []
        problems += [] if set(installed().values()) == {"3 ii"} else ["the other updates did not install"]
        source.unlink()
        results.append((title, problems))
        print(f"{'ok  ' if not problems else 'FAIL'} {title}" + "".join(f"\n       {problem}" for problem in problems), flush=True)

    start()
    ours_fails("only Valcon's own server is gone", "https://localhost:9/apt/2", "Failed to fetch https://localhost:9/apt/2")
    old = pathlib.Path(work, "old")
    old.mkdir()
    (old / "Packages").touch()
    (old / "Release").write_text("Date: Thu, 01 Oct 2020 00:00:00 UTC\nValid-Until: Mon, 30 Nov 2020 00:00:00 UTC\nSHA256:\n"
                                 f" {hashlib.sha256(b'').hexdigest()} 0 Packages\n")
    ours_fails("only Valcon's own list has expired", f"file:{old}", "is expired")
    gone()

    def in_the_background():
        # Another program holds the lock of apt's own downloads meanwhile, as Matjon does while it installs.
        holder = subprocess.Popen([sys.executable, "-c", "import fcntl, time\nlock = open('/var/cache/apt/archives/lock', 'w')\n"
                                   "fcntl.lockf(lock, fcntl.LOCK_EX)\nprint(flush=True)\ntime.sleep(600)"], stdout=subprocess.PIPE)
        holder.stdout.readline()
        admin["updates"]("fetch")
        holder.kill()
        holder.wait()
        ready = len(list(pathlib.Path(folder_ready).glob("valcon-lab-*_2_all.deb")))
        if ready != len(NAMES) or set(installed().values()) != {"1 ii"}:
            raise SystemExit(f"the background download got {ready} of {len(NAMES)} packages, installed: {sorted(set(installed().values()))}")
        gone()
    start()
    case("downloaded in the background, then installed while the server is gone", before=in_the_background)

    for kind in ("sources.list.d", "preferences.d"):
        shutil.rmtree(f"/etc/apt/{kind}")
        shutil.move(f"{work}/{kind}", f"/etc/apt/{kind}")
    os.unlink("/etc/apt/apt.conf.d/99updates-lab")
    sh("dpkg", "--purge", "--force-all", *NAMES, check=False)
    failed = [title for title, problems in results if problems]
    print(f"{len(results) - len(failed)} of {len(results)} passed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
