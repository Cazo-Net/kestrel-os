"""The rules of a bug bounty program that every scan must keep: its header and its speed.

Recon and the assistant both read them from the client's folder. Recon writes them there.
"""
import json
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .scope import ScopeError
from .text import line

FILE = "bounty.json"             # the program's rules, in the client's folder
RATE = 10                        # requests a second, until the hunter enters what the program allows
TEMPLATES = "/usr/share/nuclei-templates"
# Nuclei checks that could cause harm, change something at the client or lock accounts. Most of those that change something have
# no such tag, so LEFT_OUT names them. "instrusive" is how some checks spell it.
NEVER = "dos,fuzz,intrusive,instrusive,default-login,brute-force,bruteforce"
LEFT_OUT = "/usr/share/valcon-ai/checks-left-out.txt"
# What nuclei knows a server by that slowed or blocked the scan. It reports that under this name.
BLOCKED = "/usr/lib/valcon-recon/valcon_recon/blocked.yaml"
BLOCKING = "valcon-blocked"
SKIPPED = re.compile(r"\[INF\] Skipped (\S+) from target list as found unresponsive")     # and what it says about a host that it gave up on
WRONG = "minecraft-enum"     # takes Redis, memcached and Cassandra for a game server
# Databases, containers and control panels that are often open by mistake. naabu's list of common ports misses most of them, even
# the one of 1,000. Ports of machines in factories and hospitals are left out on purpose, as some of those can't stand a scan.
EXPOSED = ("1099,1521,1883,2181,2222,2375,2376,2379,4040,4369,4443,4848,5555,5601,5672,5984,5985,5986,6066,6379,6443,7001,7443,7474,8086,8089,"
           "8123,8161,8200,8291,8500,8834,8983,9000,9001,9042,9090,9092,9200,9300,9443,10250,10255,10443,11211,11434,15672,27017,50000,61616")
HEADER = re.compile(r"[A-Za-z][A-Za-z0-9-]{0,60}: ?[!-+\--~](?:[ -+\--~]{0,200}[!-+\--~])?")   # no comma: tools split a list there
# fingerprintx has no speed limit, and waits for ever for a server that breaks off in the middle of an answer. So it runs once for each
# port, which ends in time, and the next port waits until the program's speed allows it. A port that never answers takes it 65 seconds.
LONGEST = 120
SLOW = 10                        # below this speed it only tries what usually is on a port, with --fast
CONNECTIONS = {True: 2, False: 32}      # the most that it opens to one port, with --fast and without. A server that hangs up gets them at once
EACH = """list=$1 pause=$2 longest=$3 failed=0; shift 3
while read -r target; do
    sleep "$pause" &
    timeout -k 5 "$longest" "$@" -t "$target" </dev/null; code=$?
    [ $code != 124 ] && [ $code != 137 ] || echo "gave up on $target"
    [ $code = 0 ] || [ $code = 124 ] || [ $code = 137 ] || failed=$code
    wait
done <"$list"
exit $failed"""
FIXED = re.compile(r"""^ *(?:@Host:|-) *["']?https?://[A-Za-z0-9]""")     # a fixed address in a check


@dataclass(frozen=True)
class Rules:
    header: str = ""
    rate: int = RATE


def check_header(text):
    text = text.strip()
    if text and not HEADER.fullmatch(text):
        raise ScopeError("Write the header as Name: value, such as X-Bug-Bounty: your-name, without commas")
    return text


def rules_of(saved):
    rate = saved.get("rate")
    return Rules(check_header(str(saved.get("header") or "")), rate if type(rate) is int and 1 <= rate <= 1000 else RATE)


def unreadable(folder, error):
    return ScopeError(f"The program's rules in {Path(folder) / FILE} can't be read: {line(error)}")


def load(folder):
    """The rules of the program that a client folder is for, or None if it isn't for one."""
    try:
        return rules_of(json.loads((Path(folder) / FILE).read_text()))
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError) as e:
        raise unreadable(folder, e) from None


def pace(rate):
    """Nuclei's options for a speed. With -rl alone it sends a second's requests at once, and so up to twice as many in a second.

    Parts of eleven tenths fall within a second. It doesn't count a request that it repeats, so where a server drops requests it
    would send twice as many as it may.
    """
    return [*(["-rl", "1", "-rld", f"{-(-1000 // rate)}ms"] if rate <= 100 else ["-rl", str(rate // 11), "-rld", "100ms"]), "-retries", "0"]


def port_by_port(argv, rules=None):
    """The command that runs fingerprintx on its list one port after the other, on average no faster than the program allows."""
    at = argv.index("-l")
    pause = CONNECTIONS["--fast" in argv] / rules.rate if rules else 0
    return ["sh", "-c", EACH, "sh", argv[at + 1], f"{pause:.3f}", str(LONGEST), *argv[:at], *argv[at + 2:]]


def hides_a_request(check):
    """Whether one of a check's raw requests holds more than one request line."""
    return any(len(re.findall(r"^ *[A-Z]+ .*HTTP/[\d.]+ *$", raw, re.M)) > 1 for raw in re.split(r"^ *- *\|.*$", check, flags=re.M))


def asks_others(check):
    """Whether a check sends a request to a fixed address: after @Host, or in a list of paths."""
    paths = False
    for text in check.splitlines():
        if text.strip().endswith(":"):
            paths = text.strip(" -") == "path:"
        elif FIXED.match(text) and (paths or "@Host:" in text):
            return True
    return False


def elsewhere():
    """Nuclei's options that leave out the checks that contact a fixed address of someone else, such as api.github.com.

    No scope covers that company. Several of them send it a key that they found on the client's page, or the client's name.
    """
    found = subprocess.run(["grep", "-rlE", "--include=*.yaml", r"""^ *(@Host:|-) *["']?https?://[A-Za-z0-9]""", TEMPLATES],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.splitlines()
    checks = [text for text in (Path(path).read_text(errors="replace") for path in found) if asks_others(text)]
    # Nuclei leaves out by itself those that need no target at all.
    names = [re.search(r"^id: *(\S+)", text, re.M)[1] for text in checks if not re.search("^self-contained: *true", text, re.M)]
    return ["-eid", ",".join(sorted(names))] if names else []


def tries_a_list():
    """The web checks that try a list, such as many places for one program, and end at the first match."""
    found = subprocess.run(["grep", "-rlE", "--include=*.yaml", "^ +payloads:", f"{TEMPLATES}/http"],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.splitlines()
    return sorted(re.search(r"^id: *(\S+)", text, re.M)[1] for text in (Path(path).read_text(errors="replace") for path in found)
                  if "stop-at-first-match: true" in text)


def looks_behind():
    """The web checks that ask for the front page and follow it to another one, such as a login page. Scans don't let nuclei follow anything."""
    found = subprocess.run(["grep", "-rlE", "--include=*.yaml", "^ +(host-)?redirects: true", f"{TEMPLATES}/http"],
                           capture_output=True, text=True, stdin=subprocess.DEVNULL).stdout.splitlines()
    return sorted(re.search(r"^id: *(\S+)", text, re.M)[1] for text in (Path(path).read_text(errors="replace") for path in found)
                  if re.search(r"""^ *- *["']?\{\{BaseURL\}\}/?["']? *$|^ *GET / HTTP/""", text, re.M))


def harmless():
    """Nuclei's options that leave out the checks that change something. Without the list, no check may run."""
    if not Path(LEFT_OUT).is_file():
        raise ScopeError(f"{LEFT_OUT} is missing. It names the checks that change something, so nuclei doesn't run without it")
    return ["-etags", NEVER, "-eid", LEFT_OUT, "-eid", WRONG]


def left_out(check):
    """What a check does that keeps it from running, such as "deletes something", or ""."""
    kind = ""
    for text in Path(LEFT_OUT).read_text().splitlines():
        if text.startswith("# "):
            kind = text[2:]
        elif text.casefold() == check.casefold():
            return kind
    return ""


def no_header():
    """Nuclei's options that leave out the checks that can't send a header.

    Nuclei adds it only to plain web requests. Other kinds go out without it, and so do web checks with a digest login,
    those that send a bare HTTP/1.0 request, and those that hide a second request in the first one (only that one gets it).
    -ept leaves out a check of one kind, but runs one that mixes kinds, so all of these are looked up and named.
    """
    def search(pattern):
        found = subprocess.run(["grep", "-rlE", "--include=*.yaml", pattern, f"{TEMPLATES}/http", f"{TEMPLATES}/ssl"],
                               capture_output=True, text=True, stdin=subprocess.DEVNULL)
        return found.stdout.splitlines()
    found = search(r"^(tcp|network|javascript|websocket):|^ *digest-username:|^ *GET / HTTP/1\.0$")
    found += [path for path in search("^ *unsafe: true") if hides_a_request(Path(path).read_text(errors="replace"))]
    names = [f"{TEMPLATES}/{kind}" for kind in ("network", "javascript", "websocket")] + sorted(set(found))
    return ["-ept", "tcp,javascript,websocket", "-et", ",".join(names)]
