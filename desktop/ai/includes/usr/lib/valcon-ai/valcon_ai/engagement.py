"""The records of a chat: every run and, for a client, the scope, findings and report."""
import datetime
import json
import os
import re
import shutil
import subprocess
from itertools import islice
from pathlib import Path

from . import program, sandbox
from .scope import Scope, ScopeError, Target, is_net, matches, parse_host
from .text import clean, defuse, line
from .tools import hosts_in

HOME = Path.home() / "engagements"
SEVERITIES = ["critical", "high", "medium", "low", "info"]
# What Valcon puts around a run's output before the model sees it: its title and the two marker lines.
FRAME = re.compile(r"-{3} (?:END OF )?UNTRUSTED OUTPUT [0-9a-f]{8} -{3}"
                   r"|\bRun \d+(?:: [\w-]+)?, (?:exit -?\d+|stopped by the user|timed out|not finished|saved output)\.?")
GOES_ON = re.compile(r"\w|\.\d")  # after a match: 2.4.4 is not in 2.4.49
LOW = 1_000_000        # free bytes. Most tools don't say that a full disk cut their output off
BEGINS = re.compile(r"(?<!\d)(?<!\d\.)(?=\d)|(?=\D)")  # before one: 2.4.49 is not in 12.4.49


def flat(text):
    """Text in small letters without white space and quotes, and where in it each character was."""
    kept = [(c.lower()[0], i) for i, c in enumerate(text) if not (c.isspace() or c in "\"'`\\")]
    return "".join(c for c, _ in kept), [i for _, i in kept]


def whole_lines(text, start, end):
    """Where the lines around text[start:end] begin and end."""
    last = text.find("\n", end)
    return text.rfind("\n", 0, start) + 1, last if last >= 0 else len(text)


def rows(text, start, end, limit=500):
    """The whole lines around text[start:end], or as much around its start as fits."""
    first, last = whole_lines(text, start, end)
    found = text[first:last]
    if len(found) <= limit:
        return found
    begin = max(0, min(start - first - limit // 3, len(found) - limit + 2))
    cut = found[begin:begin + limit - 2]
    return "…" * (begin > 0) + cut + "…" * (begin + len(cut) < len(found))


def versions(output, words):
    """The output as flat() is to search it. All of a large one takes seconds, so the first lines that hold the words as they are come first."""
    if "\n" not in words and "\x1b" not in output:       # an escape sequence can hide more than its own line
        if near := list(islice((row for row in output.split("\n") if words in row), 100)):
            yield clean("\n".join(near))
    yield clean(output)
    yield defuse(output)


def quote(output, words, host, other=lambda lines: False):
    """The part of a run's output that the model points at, in the output's own words, or None.

    A small model rarely copies exactly. It changes quotes and line breaks, takes Valcon's frame along, or
    writes a sentence about what it saw. Only what the output says is evidence, so that is what is kept.
    host is the target's name or address, and other says whether lines of the output are about another one.
    """
    words = FRAME.sub(" ", words).strip()
    wanted = flat(words)[0]
    for seen in versions(output, words) if len(wanted) > 3 else ():
        text, where = flat(seen)
        at = text.find(wanted)
        while at >= 0:
            start, end = where[at], where[at + len(wanted) - 1] + 1
            if BEGINS.match(seen, start) and not GOES_ON.match(seen, end) \
                    and not other(seen[slice(*whole_lines(seen, start, end))]):
                return words if seen[start:end] == words and len(words) <= 500 else rows(seen, start, end)
            at = text.find(wanted, at + 1)
    # A sentence: the numbers and names in it, such as a version or a header, must all be in one line of the output.
    known = re.compile(rf"(https?://)?{re.escape(host)}(:\d+)?/?|cve-[\d-]+")  # the target and the CVE number show nothing
    exact = {w.strip(".:").lower() for w in re.split(r"[\s\"'`,;()\[\]{}<>]+", words)}
    exact = [re.compile((r"(?<!\d)(?<!\d\.)" if w[0].isdigit() else r"(?<![\w.])") + rf"{re.escape(w)}(?!{GOES_ON.pattern})")
             for w in exact if len(w) > 3 and re.search(r"[\d/._:=@-]", w) and not known.fullmatch(w)]
    found = [row for row in clean(output).split("\n")
             if exact and all(e.search(row.lower()) for e in exact) and not other(row)]
    named = re.compile(rf"(?<![\w.-]){re.escape(host)}(?![\w-]|\.\w)", re.I)
    row = next((r for r in found if named.search(r)), found[0] if found else None)
    return row and rows(row, min(e.search(row.lower()).start() for e in exact), len(row))


def shortened(names, most=20):
    return line(", ".join(names[:most]), 2000) + (f" and {len(names) - most} more" if len(names) > most else "")


def given(where, targets):
    """Whether HOST:PORT is a web server that nuclei was given. It also gives up on ports that only a check asks for, and those are mostly closed."""
    host, _, port = where.rpartition(":")
    try:
        host = parse_host(host.strip("[]"))
        for t in map(Target, targets):
            ports = (t.port,) if t.port else (443,) if t.text.startswith("https:") else (80,) if t.is_url else (80, 443)
            if int(port) in ports and matches(host, str(t.host)):
                return True
    except (ScopeError, ValueError):
        pass
    return False


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def client_folders():
    """Where clients' files are kept. A chat for one client sees nothing else in them."""
    return [p.resolve() for p in (Path.home() / "engagements", Path.home() / "Vaults") if p.is_dir()]


class Damaged(ValueError):
    """The list of findings can't be read. It is left as it is, so that someone can still repair it."""


class Workspace:
    """A folder with an action log and the output of every run. work/ is where commands may write."""

    scope = None
    active = None      # the running command
    stopped = False

    def __init__(self, folder):
        self.folder = Path(folder).resolve()
        self.runs_dir, self.work = self.folder / "runs", self.folder / "work"
        self.refuse_links()
        for d in (self.folder, self.runs_dir, self.work):
            d.mkdir(mode=0o700, parents=True, exist_ok=True)

    def refuse_links(self):
        """Valcon writes to files with known names here. In a folder from someone else, a link with such a name leads to another file."""
        for d in (self.folder, self.runs_dir):
            for path in d.iterdir() if d.is_dir() else ():
                if path.is_symlink() or not (path.is_file() or path.is_dir()):
                    raise ScopeError(f"{path} is a link or a special file, so this folder was not opened. "
                                     "Valcon could change a file somewhere else through it.")

    def log(self, event, **details):
        """Append to the record of what was suggested, refused, approved and run."""
        with open(self.folder / "log.jsonl", "a") as f:
            f.write(json.dumps({"time": now(), "event": event, **details}, ensure_ascii=False) + "\n")

    def runs(self):
        found = []
        for path in sorted(self.runs_dir.glob("[0-9]*-*.json")):
            number, _, tool = path.stem.partition("-")
            run = {"run": int(re.match(r"\d+", number)[0]), "command": [tool], "targets": [], "started": "", "output": path.stem + ".txt",
                   "result": "its record can't be read"}
            try:
                saved = json.loads(path.read_text())
                run |= saved if type(saved["run"]) is int else {}
            except (OSError, ValueError, KeyError, TypeError):
                pass    # a full disk or a power cut can leave half a file. The run did take place, so it stays in the list
            found.append(run)
        return found

    def output(self, number):
        for run in self.runs():
            if run["run"] == number:
                return (self.runs_dir / Path(run["output"]).name).read_text(errors="replace")
        raise KeyError(number)

    def next_run(self):
        """A number that no file in runs/ has, also not one of a run that never got as far as its record."""
        return max((int(m[0]) for p in self.runs_dir.iterdir() if (m := re.match(r"\d+(?=-)", p.name))), default=0) + 1

    def claim(self, number, targets):
        """Write the targets of a run. Another window can have the same folder open, and must not take the same number."""
        try:
            with open(self.list_file(number), "x") as f:
                f.write("\n".join(targets) + "\n")
        except FileExistsError:
            raise OSError(f"run {number} was started in another window in the meantime. Start this one again") from None

    def list_file(self, number):
        return self.runs_dir / f"{number:03d}-targets.txt"

    def hosts_file(self, number, pins):
        """Write the addresses that names were found at. The scanners read /etc/hosts before they ask DNS. With this in its
        place they only contact the addresses that were checked, also when a name starts to point elsewhere during the scan."""
        path = self.runs_dir / f"{number:03d}-hosts.txt"
        lines = ["127.0.0.1 localhost", "::1 localhost", *(f"{address} {name}" for name, found in pins.items() for address in found)]
        path.write_text("\n".join(lines) + "\n")
        return path

    def address_list(self, number, targets, pins):
        """Give naabu one checked IPv4 and one IPv6 address for each name. It would scan only one of them, but a firewall often forgets IPv6.
        It asks DNS also about names in the hosts file."""
        names = {}
        for t in targets:
            found = {":" in a: a for a in sorted(pins.get(t, ()), reverse=True)}      # the first of each kind
            for a in [found[six] for six in sorted(found)] or [t]:
                names.setdefault(a, []).append(t)
        self.list_file(number).write_text("\n".join(names) + "\n")
        return names

    @staticmethod
    def named(output, names):
        """Put the names back into what naabu printed."""
        out = []
        for text in output.splitlines():
            try:
                r = json.loads(text) if text.startswith("{") else None
                found = names.get(r["ip"] if r else text.rpartition(":")[0], [])
            except (ValueError, KeyError, TypeError):
                found = []
            out += [json.dumps({**r, "host": n}) if r else f"{n}:{text.rpartition(':')[2]}" for n in found] or [text]
        return "\n".join(dict.fromkeys(out)) + "\n" * output.endswith("\n")     # a port can be open on both addresses of a name

    @staticmethod
    def refusals(output, targets):
        """Take what nuclei says about itself out of its output, and one line for each refused request. Returns the rest, and what it told."""
        refused, gave_up, out = {}, [], []
        head, end, rest = output.partition("\t\tprojectdiscovery.io\n")
        # Its name in large letters comes first, and may have a warning before it
        output = "\n".join(row for row in head.split("\n") if not re.fullmatch(r"[ _/\\(),.v\d]*", row)) + "\n" + rest if end else output
        for row in output.split("\n"):
            if m := re.match(rf"\[{program.BLOCKING}\] (?:\[\w+\] )+(http://[^/?#\s]+?(?=:80\b|[/?#\s])|https://[^/?#\s]+?(?=:443\b|[/?#\s]))", row + " "):
                refused[m[1]] = refused.get(m[1], 0) + 1
            elif m := program.SKIPPED.match(row):
                gave_up += [m[1]] if m[1] not in gave_up and given(m[1], targets) else []
            elif not re.match(r"\[(\x1b\[\d+m)?(INF|WRN|ERR)(\x1b\[0m)?\] ", row):
                out.append(row)
        said = [f"these servers slowed or blocked the scan: {shortened([f'{w} ({n} request' + 's' * (n > 1) + ')' for w, n in refused.items()])}"] if refused else []
        said += [f"these stopped answering, so not every check ran: {shortened(gave_up)}"] if gave_up else []
        return "\n".join(out), "; ".join(said)

    def run(self, number, argv, targets, timeout, pins=None):
        """Run an approved scan without a shell, and keep its output. pins are the addresses of names, to hold the scan to."""
        self.claim(number, targets)
        names = self.address_list(number, targets, pins) if pins and Path(argv[0]).name == "naabu" else {}
        # Only what a tool needs: no proxy, API key or cloud setting comes in from the session.
        env = {k: os.environ[k] for k in ("HOME", "LANG", "USER") if k in os.environ}
        env |= {"PATH": "/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin", "TERM": "dumb"}
        env["HF_MAX_HOSTS"] = "10000000"  # or httpx, katana and nuclei read only 4096 names of the hosts file, and ask DNS for the rest. HF_LOAD_ALL would let the names expire after 5 minutes
        held = program.port_by_port(argv, program.load(self.folder)) if Path(argv[0]).name == "fingerprintx" else argv
        if pins and Path(argv[0]).name == "testssl":  # it asks DNS when a name has two addresses in the hosts file
            address = next((a for found in pins.values() for a in found if ":" not in a), None) or next(iter(pins.values()))[0]
            held = [argv[0], *(["-6"] if ":" in address else []), "--ip", address, *argv[1:]]
        # Nuclei's own checks of the kind that sees refusals would end others early, and no option leaves them out.
        others = Path(program.TEMPLATES, "http/global-matchers") if "-egm" in argv else None
        if pins or others and others.is_dir():
            held = sandbox.with_hosts(held, self.hosts_file(number, pins) if pins else None, others if others and others.is_dir() else None)
        record = self._run(number, held, argv, targets, timeout, cwd=self.runs_dir, env=env)
        if names:
            path = self.runs_dir / record["output"]
            path.write_text(self.named(path.read_text(errors="replace"), names))
        if Path(argv[0]).name == "nuclei":
            path = self.runs_dir / record["output"]
            output, record["blocked"] = self.refusals(path.read_text(errors="replace"), targets)
            path.write_text(output)
            self.keep(path.stem, record)
        return record

    def closed(self, path):
        """Whether a file belongs to another client than the one that is open."""
        return self.scope is not None and sandbox.closed(path, client_folders(), self.folder)

    def run_local(self, number, command, timeout):
        """Run an approved shell command in the sandbox, and keep its output."""
        others = {"hide": client_folders(), "keep": self.folder} if self.scope is not None else {}
        self.claim(number, [])
        argv = sandbox.wrap(["bash", "-c", command], self.work, Path.cwd(), **others)
        return self._run(number, argv, ["bash", "-c", command], [], timeout)

    def stop(self):
        """End the running command, from another thread."""
        if self.active:
            self.stopped = True
            sandbox.stop(self.active)

    def _run(self, number, argv, shown, targets, timeout, **how):
        name = f"{number:03d}-{Path(shown[0]).name}"
        record = {"run": number, "command": shown, "targets": targets, "started": now(), "output": name + ".txt", "result": "not finished"}
        self.keep(name, record)     # now already, so that a run that is cut off is in the list too
        with open(self.runs_dir / record["output"], "wb") as out:
            p = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                 start_new_session=True, **how)
            self.active, self.stopped = p, False
            try:
                p.wait(timeout)
                record["result"] = "stopped by the user" if self.stopped else f"exit {p.returncode}"
            except (subprocess.TimeoutExpired, KeyboardInterrupt) as e:
                record["result"] = "stopped by the user" if isinstance(e, KeyboardInterrupt) else "timed out"
                sandbox.stop(p)
        self.active = None
        if record["result"] == "exit 0" and shutil.disk_usage(self.runs_dir).free < LOW:
            record["result"] = "the disk is full, so its output may not be complete"
        record["ended"] = now()
        self.keep(name, record)
        return record

    def keep(self, name, record):
        tmp = self.runs_dir / f"{name}.new"
        tmp.write_text(json.dumps(record, indent=1))
        tmp.replace(self.runs_dir / f"{name}.json")


class Engagement(Workspace):
    """A client's folder. scope.toml in it says what may be tested."""

    def __init__(self, folder):
        self.scope = Scope.load(Path(folder) / "scope.toml")
        super().__init__(folder)

    def reload_scope(self):
        self.scope = Scope.load(self.folder / "scope.toml")

    @classmethod
    def create(cls, folder, client, authorisation, targets, exclude, start=None, end=None):
        folder = Path(folder)
        Scope(client, authorisation, targets, exclude, start, end)  # refuse a bad scope before writing
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        text = "# What the client has approved. The assistant reads this file and cannot change it.\n"
        text += "# *.example.com covers subdomains only; list example.com as well to include it.\n"
        text += "# start and end are dates such as 2027-01-31, and are optional.\n"
        for key, value in (("client", client), ("authorisation", authorisation),
                           ("targets", targets), ("exclude", exclude)):
            text += f"{key} = {json.dumps(value, ensure_ascii=False)}\n"
        for key, value in (("start", start), ("end", end)):
            text += f"{key} = {value}\n" if value else ""
        with open(folder / "scope.toml", "x") as f:
            try:
                f.write(text)
                f.flush()
            except OSError:   # a full disk. Half a scope would block this name from now on
                os.unlink(folder / "scope.toml")
                raise
        return cls(folder)

    def findings(self):
        path = self.folder / "findings.json"
        try:
            found = json.loads(path.read_text())
            if isinstance(found, list):
                found = [{"run": 0, "evidence": "", "impact": "", "fix": "", **{k: v for k, v in f.items() if v is not None}} for f in found]
                if all(isinstance(f["run"], int) and f["severity"] in SEVERITIES and all(isinstance(f.get(k, []), list) for k in ("also", "from", "pictures"))
                       and all(isinstance(f.get(k, ""), str) for k in ("title", "target", "evidence", "about", "impact", "steps", "proof", "fix", "refs", "fixed"))
                       and isinstance(f["title"], str) and isinstance(f["target"], str) for f in found):
                    return found
        except FileNotFoundError:
            return []
        except (ValueError, TypeError, KeyError, AttributeError):
            pass
        raise Damaged(f"The list of findings is damaged: {path}. Valcon has not changed it. Put a copy from a backup in its place, "
                      "or move the file away to begin a new list.")

    def check_finding(self, f):
        """Return a finding in standard form. Raises ValueError if the evidence is missing."""
        severity = line(f.get("severity", "")).lower()
        if severity not in SEVERITIES:
            raise ValueError(f"severity must be one of {', '.join(SEVERITIES)}")
        target = self.scope.check(line(f.get("target", "")))
        try:
            number = int(f.get("run"))
            output = self.output(number)
        except (KeyError, TypeError, ValueError):
            raise ValueError("give the number of the run that shows this") from None
        host = target.host  # an address is kept as a network of one
        name = str(host.network_address if is_net(host) and host.num_addresses == 1 else host)

        def other(lines):
            """Lines that name hosts of this client, but not the target, show nothing about it."""
            hosts = []
            for found in hosts_in(lines):
                try:
                    hosts.append(self.scope.check(found).host)
                except ScopeError:
                    pass
            return bool(hosts) and not any(matches(h, str(host)) for h in hosts)

        evidence = quote(output, str(f.get("evidence", "")), name, other)
        if not evidence:
            raise ValueError(f"the output of run {number} does not show this evidence for {target.text}. "
                             "Read it with read_run, and give a few words copied from a line about that target")
        result = {"title": line(f.get("title", "")), "severity": severity, "target": target.text,
                  "run": number, "evidence": line(evidence, 600)}
        for key in ("impact", "fix"):
            result[key] = line(f.get(key, ""), 1500)
        if not result["title"]:
            raise ValueError("a finding needs a title")
        return result

    def add_finding(self, finding):
        self.write_findings(self.findings() + [finding])

    def write_findings(self, found):
        tmp = self.folder / "findings.json.new"
        with open(tmp, "w") as f:
            f.write(json.dumps(found, indent=1, ensure_ascii=False))
            f.flush()
            os.fsync(f.fileno())    # or a power cut can leave an empty file
        tmp.replace(self.folder / "findings.json")

    def report(self, summary, system):
        """Write a new draft report and return its path. Facts come from the records only."""
        s = self.scope
        found = sorted(self.findings(), key=lambda f: (bool(f.get("fixed")), SEVERITIES.index(f["severity"])))

        def code(text):
            fence = "`" * (max((len(m) for m in re.findall(r"`+", text)), default=0) + 1)
            return f"{fence} {text} {fence}" if "`" in text else f"`{text}`"

        def plain(text):
            return re.sub(r"([\\`*_\[\]<>#|])", r"\\\1", text)

        out = [f"# Security test report: {plain(line(s.client))}", "",
               "**Draft. A tester must check every statement before this goes to the client.**", "",
               f"- Written permission: {plain(line(s.authorisation))}",
               f"- Approved targets: {', '.join(code(t) for t in s.targets)}"]
        if s.exclude:
            out.append(f"- Excluded: {', '.join(code(t) for t in s.exclude)}")
        out += [f"- Drafted: {datetime.date.today()}, on {system}", "", "## Summary", "", clean(summary).strip(), "",
                "## Findings", ""]
        if not found:
            out += ["No findings have been recorded.", ""]
        for i, f in enumerate(found, 1):
            out += [f"### {i}. {plain(f['title'])}", "", f"- Severity: {f['severity']}", f"- Target: {code(f['target'])}",
                    f"- Evidence (run {f['run']}): {code(f['evidence'])}" if f["run"] else "- Found by hand", ""]
            # Nazron keeps more about a finding than the assistant does.
            more = [f"- Fixed. Tested again on {line(f['fixed'])[:10]}"] if f.get("fixed") else []
            more += [f"- Also at: {', '.join(code(t) for t in f['also'])}"] if f.get("also") else []
            more += [f"- Pictures: {', '.join(code(f'screenshots/{line(n)}') for n in f['pictures'])}"] if f.get("pictures") else []
            out[-1:] = [*more, ""]
            for key, name in (("about", "What is wrong."), ("impact", "Impact."), ("steps", "How to repeat it."), ("fix", "How to fix it.")):
                out += [f"**{name}** {plain(f[key])}", ""] if f.get(key) else []
            if f.get("proof"):
                fence = "`" * max(3, 1 + max((len(m) for m in re.findall(r"`+", f["proof"])), default=0))
                out += ["**Proof.**", "", fence, f["proof"], fence, ""]
            if f.get("refs"):
                out += ["**References.**", "", *(f"- {plain(r.strip())}" for r in f["refs"].split("\n") if r.strip()), ""]
        out += ["## Commands run", "", "| Run | Started | Tool | Targets | Result |", "| --- | --- | --- | --- | --- |"]
        for r in self.runs():
            if not r["targets"]:
                continue  # a local command, which tested nothing
            shown = ", ".join(code(t) for t in r["targets"][:5]) + (f" and {len(r['targets']) - 5} more" if len(r["targets"]) > 5 else "")
            out.append(f"| {r['run']} | {r['started']} | {plain(Path(r['command'][0]).name)} | {shown} | {r['result']} |")
        n = 1
        while True:  # never replace a draft that the tester may have edited
            path = self.folder / f"report-{n}.md"
            try:
                with open(path, "x") as fh:
                    fh.write("\n".join(out) + "\n")
                return path
            except FileExistsError:
                n += 1


def create(name, client, permission, targets, exclude, *dates):
    """Make a client folder from text that the user typed. The command and all windows use this."""
    name = name.strip()
    if not name or Path(name).name != name or name.startswith("."):
        raise ScopeError("Use a plain folder name, without slashes.")
    if not client.strip() or not permission.strip():
        raise ScopeError("The client name and the written permission are both needed.")
    if (HOME / name / "scope.toml").exists():
        raise ScopeError(f"{name} already has a scope. Edit {HOME / name / 'scope.toml'} to change it.")
    days = []
    for text in dates:
        try:
            days.append(datetime.date.fromisoformat(text.strip()) if text.strip() else None)
        except ValueError:
            raise ScopeError(f"{text!r} is not a date like 2027-01-31") from None
    return Engagement.create(HOME / name, client.strip(), permission.strip(), targets.split(), exclude.split(), *days)
