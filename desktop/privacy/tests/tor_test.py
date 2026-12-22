"""Test the private browser on a small Tor network inside the virtual machine. run.sh starts this."""
import json
import pathlib
import subprocess
import sys
import time

import lab
from leak_test import as_user, check, checks

TOR = lab.DIR / "tor"
RELAYS = {f"lab{i}": f"203.0.113.{20 + i}" for i in range(1, 6)}
AUTHORITIES = ["lab1", "lab2", "lab3"]
SHARED = """TestingTorNetwork 1
AssumeReachable 1
PathsNeededToBuildCircuits 0.67
TestingV3AuthInitialVotingInterval 20
TestingV3AuthInitialVoteDelay 4
TestingV3AuthInitialDistDelay 4
V3AuthVotingInterval 20
V3AuthVoteDelay 4
V3AuthDistDelay 4
"""


def tor_network():
    TOR.mkdir()
    (TOR / "resolv.conf").write_text(f"nameserver {lab.ISP}\n")
    lines = []
    for name, address in RELAYS.items():
        d = TOR / name
        (d / "keys").mkdir(parents=True, mode=0o700)
        lab.sh(f"chmod 700 {d}; ip -n isp address add {address}/32 dev lo")
        text = (f"DataDirectory {d}\nNickname {name}\nAddress {address}\nOutboundBindAddress {address}\nORPort {address}:5000\n"
                f"DirPort {address}:7000\nSocksPort 0\nContactInfo lab\nLog notice file {d}/log\nExitRelay 1\nExitPolicy accept *:*\n"
                f"ServerDNSResolvConfFile {TOR}/resolv.conf\nServerDNSDetectHijacking 0\nServerDNSAllowBrokenConfig 1\nShutdownWaitLength 0\n")
        if name in AUTHORITIES:
            text += ("AuthoritativeDirectory 1\nV3AuthoritativeDirectory 1\nTestingDirAuthVoteExit *\nTestingDirAuthVoteGuard *\n"
                     "TestingDirAuthVoteHSDir *\n")
            lab.sh(f"cd {d}/keys && echo lab | tor-gencert --create-identity-key -m 12 -a {address}:7000 --passphrase-fd 0")
        (d / "torrc").write_text(SHARED + text)
        print_ = lab.sh(f"tor --defaults-torrc /dev/null -f {d}/torrc --DirAuthority 'x orport=1 v3ident={'A' * 40} 127.0.0.1:1 {'A' * 40}' --list-fingerprint --quiet || tor --defaults-torrc /dev/null -f {d}/torrc --DirAuthority 'x orport=1 v3ident={'A' * 40} 127.0.0.1:1 {'A' * 40}' --list-fingerprint")
        if name in AUTHORITIES:
            identity = next(l.split()[1] for l in (d / "keys/authority_certificate").read_text().splitlines() if l.startswith("fingerprint"))
            own = "".join(print_.splitlines()[-1].split()[1:])
            lines.append(f"DirAuthority {name} orport=5000 no-v2 v3ident={identity} {address}:7000 {own}")
    authorities = "\n".join(lines) + "\n"
    for name in RELAYS:
        with open(TOR / name / "torrc", "a") as f:
            f.write(authorities)
        subprocess.Popen(["ip", "netns", "exec", "isp", "tor", "--defaults-torrc", "/dev/null", "-f", TOR / name / "torrc", "--quiet"],
                         start_new_session=True)
    pathlib.Path("/etc/valcon-privacy").mkdir(exist_ok=True)
    pathlib.Path("/etc/valcon-privacy/torrc").write_text(SHARED + authorities)


def web_site():
    """www.test over HTTPS, with a certificate that the test installs in Firefox by policy."""
    (lab.DIR / "ext").write_text("subjectAltName=DNS:www.test\n")
    lab.sh(f"cd {lab.DIR} && openssl req -newkey rsa:2048 -nodes -subj /CN=www.test -keyout www.key -out www.csr && "
           "openssl x509 -req -in www.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 30 -extfile ext -out www.crt && "
           "cp ca.crt /etc/lab-ca.crt && chmod 644 /etc/lab-ca.crt")
    policies = pathlib.Path("/etc/firefox/policies/policies.json")
    policies.parent.mkdir(parents=True, exist_ok=True)
    policies.write_text(json.dumps({"policies": {"Certificates": {"Install": ["/etc/lab-ca.crt"]}}}))
    code = ("import http.server as h, os, ssl\n"
            f"os.chdir('{lab.DIR}/www')\n"
            "c = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)\n"
            f"c.load_cert_chain('{lab.DIR}/www.crt', '{lab.DIR}/www.key')\n"
            f"s = h.ThreadingHTTPServer(('{lab.WEB}', 443), h.SimpleHTTPRequestHandler)\n"
            "s.socket = c.wrap_socket(s.socket, server_side=True)\n"
            "s.serve_forever()")
    subprocess.Popen(["ip", "netns", "exec", "isp", "python3", "-u", "-c", code], stderr=open(lab.DIR / "https.log", "w"), start_new_session=True)


def main():
    if not (lab.DIR / "ca.crt").exists():
        lab.start()
    tor_network()
    web_site()
    end = time.time() + 150
    while time.time() < end and not all((TOR / n / "cached-microdesc-consensus").exists() or (TOR / n / "cached-consensus").exists() for n in RELAYS):
        time.sleep(2)
    time.sleep(25)  # until a vote that includes all relays
    print("Tor network is up:", lab.sh(f"grep -c '^r ' {TOR}/lab1/cached-consensus", False), "relays", flush=True)

    listening = lab.sh("ss -tulnpH | grep tor", False)
    dns_before = (lab.DIR / "dns-isp.log").read_text().count("query[")
    with lab.Capture() as wire:
        rc, out = as_user("valcon", "env", "VALCON_DEBUG=1", "timeout", "300", "valcon-privacy", "browse", "--headless", "--screenshot",
                          "/home/valcon/Downloads/page.png", "--window-size=900,600", "https://www.test/")
    log = (lab.DIR / "https.log").read_text()
    seen = {line.split()[0] for line in log.splitlines() if "GET / " in line}
    shot = pathlib.Path("/home/valcon/Downloads/Private browsing/page.png")
    check("The private browser loads a page through Tor", rc == 0 and shot.exists() and seen and seen <= set(RELAYS.values()),
          f"the site saw {seen or 'nobody'}" if rc == 0 else out[-500:])
    relays = " or ".join(f"host {a}" for a in RELAYS.values())
    outside = wire.packets(f"not ({relays}) and not arp and not icmp6 and not (udp and (port 67 or port 68)) and not dst host ff02::16")
    check("Nothing else leaves, not even a DNS lookup", not outside and wire.packets(relays), "\n".join(outside[:6]))
    check("Tor's exit looked the name up", (lab.DIR / "dns-isp.log").read_text().count("query[") > dns_before)
    check("Tor does not run or listen outside the session", not listening and not lab.sh("pgrep -u valcon -x tor", False), listening)
    left = lab.sh("find /run/user/1000 /home/valcon -name 'valcon-tor*' -o -name '*.sqlite' -o -name user.js", False)
    check("The browsing profile is gone", not left, left)

    script = ("import sys, pathlib; sys.path.insert(0, '/usr/lib/valcon-privacy'); import browse, os, subprocess, socket\n"
              "f = pathlib.Path('/tmp/sandbox-try'); (f / 'profile').mkdir(parents=True, exist_ok=True); browse.SAVED.mkdir(parents=True, exist_ok=True)\n"
              "s = socket.socket(socket.AF_UNIX); s.bind(str(f / 'socks'))\n"
              "c = browse.sandbox(f, []); c = c[:c.index('--') + 1]\n"
              "print(subprocess.run([*c, 'sh', '-c', sys.argv[1]], capture_output=True, text=True).stdout)")
    (pathlib.Path("/tmp/try.py")).write_text(script)
    pathlib.Path("/home/valcon/client-notes.txt").write_text("secret")
    lab.sh("chown valcon /home/valcon/client-notes.txt")
    rc, out = as_user("valcon", "python3", "-B", "/tmp/try.py",
                      f"ls /sys/class/net; cat /proc/net/dev | grep -c :; curl -sm3 http://{lab.WEB} && echo REACHED; "
                      "getent hosts www.test && echo RESOLVED; cat ~/client-notes.txt && echo READ; ls /run/dbus /run/user/private; echo END")
    check("Inside the sandbox there is no network, no home folder and no system bus",
          "END" in out and not any(w in out for w in ("REACHED", "RESOLVED", "READ", "eth0", "system_bus")), out[-500:])

    pathlib.Path("/etc/valcon-privacy/torrc").write_text(SHARED + f"DirAuthority gone orport=5000 no-v2 v3ident={'B' * 40} 203.0.113.99:7000 {'B' * 40}\n")
    lab.sh("rm -rf /home/valcon/.local/state/valcon-privacy/tor")
    started = time.time()
    rc, out = as_user("valcon", "timeout", "200", "valcon-privacy", "browse", "--headless", "https://www.test/")
    check("Without Tor the browser does not open", rc == 1 and "Tor could not connect" in out, f"{time.time() - started:.0f} s: {out.splitlines()[-1][:200]}")
    failed = [c for c in checks if not c["passed"]]
    print(f"{len(checks) - len(failed)} of {len(checks)} Tor checks passed", flush=True)
    pathlib.Path("/run/tor-results.json").write_text(json.dumps(checks, indent=2) + "\n")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
