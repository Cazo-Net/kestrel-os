"""The hunter's reports to bug bounty programs, from the first note until they are sent. No window and no network code here.

A report is a file in the workspace, so it is sealed, backed up and deleted together with it. Valcon fills in only what it
knows. The hunter says how the bug works and what it is good for, because no scanner knows that.
"""
import datetime
import difflib
import html
import json
import re
import unicodedata
from dataclasses import asdict, dataclass, field
from urllib.parse import unquote

from valcon_ai.scope import ScopeError, Target, matches, parse_host
from valcon_ai.text import clean, line

from .bounty import OTHERS, ascii_name, split
from .platforms import PlatformError, Unsure
from .space import hold

FOLDER, PICTURES = "reports", "screenshots"
SEVERITIES = ["critical", "high", "medium", "low"]
LONGEST = {"bugcrowd": 25_000, "bugcrowd-eu": 25_000}      # characters that the platform's form takes
# What must not go to anyone: keys and sessions, which a copied request often holds. (what it is, how it looks)
SECRETS = [("a cookie", re.compile(r"^[^\S\n]*(?:set-)?cookie\s*:\s*\S", re.I | re.M)),
           ("a login header", re.compile(r"\bauthorization\s*:\s*(?:basic|bearer|token|digest)\s+[A-Za-z0-9._~+/=:-]{8,}", re.I)),
           ("a token", re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")),
           ("an access key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b|\bgh[pousr]_[A-Za-z0-9]{30,}|\bsk_live_[A-Za-z0-9]{16,}|\bxox[abeoprs]-[A-Za-z0-9-]{10,}|\bxapp-[A-Za-z0-9-]{10,}"
                                      r"|\bgithub_pat_\w{20,}|\bgl[a-z]{2,6}-[\w-]{16,}|\bsk-[\w-]{20,}|\b[rs]k_(?:live|test)_[A-Za-z0-9]{16,}|\bwhsec_\w{16,}|\bnpm_[A-Za-z0-9]{30,}"
                                      r"|\bpypi-[\w-]{30,}|\bAIza[\w-]{30,}|\bGOCSPX-[\w-]{20,}|\bSG\.[\w-]{16,}\.[\w-]{16,}|\bhf_[A-Za-z0-9]{30,}|\bdckr_pat_[\w-]{20,}"
                                      r"|\bhooks\.slack\.com/(?:services|workflows)/[\w/-]{10,}|\bdiscord(?:app)?\.com/api/webhooks/[\w/-]{10,}")),
           ("a password hash", re.compile(r"[$](?:[1-7y]|2[abxy]|P|H|S|apr1|scrypt|argon2\w*|pbkdf2[\w-]*|krb5\w*)[$][^\s\"':]{8,}|\{(?:s?sha\d*|s?md5|crypt|pbkdf2[\w-]*)\}[\w+/=$.]{8,}"
                                          r"|\bscram-sha-\d+[$][^\s\"']{8,}|\bpbkdf2_\w+[$][^\s\"']{8,}", re.I)),
           (MAYBE := "what can be a password hash", re.compile(r"(?<![0-9a-f])[0-9a-f]{32}(?![0-9a-f])", re.I)),     # or a number of something else
           ("a private key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----(?s:.*?-----END [A-Z ]*PRIVATE KEY-----|.*)"))]
# A setting with a password or key, as in a file that a server gave away. A value of stars is covered already. A value without
# quotes ends with its line, because a password can hold any character. In a web address it ends with the next part.
NAME = r"""(?:passw(?:or)?d|passphrase|(?:(?<![a-z])|db|user|root|admin|mail|smtp)pass(?![a-z])|pwd(?!\s*=\s*/)|secret|token|(?:api|app|access|private|encryption)[_-]?key)[\w-]{0,40}"""
BLOCK, PART, QUOTED, QUERY, ELEMENT, BARE, LOGIN = VALUES = [re.compile(x, re.I) for x in (
    # name: | with the value in the lines below, which stand further in
    rf"""(?m:^)((?P<in>[^\S\n]*)(?:- )?\\?["']?[\w.-]{{0,99}}?{NAME}\\?["']?[^\S\n]*:[^\S\n]*[|>][^\n]*\n)(?P=in)[^\S\n]+\S[^\n]*(?:\n(?:[^\S\n]*\n)*(?P=in)[^\S\n]+\S[^\n]*)*""",
    # a part of a form that is sent in parts: the value stands below an empty line
    rf"""(\bform-data;[^\n]{{0,200}}?\bname=\\?["']?[\w.\[-]{{0,40}}?{NAME}\]?\\?["']?[^\n]*\n(?:[^\r\n]+\r?\n)*\r?\n)(?!\*+\r?(?:\n|$))(?:(?!\r?\n--)[\s\S])+""",
    # name = "value", "name": "value", 'name' => 'value', ['name'] = 'value', define('name', 'value'), name="..." value="..."
    rf"""({NAME}(?:\\?["']\]?)?\s*(?:=>|:=|[:=]|(?<=["'])\s*,|(?<=["'])\s*\bvalue\s*=)\s*(\\?["']))(?!\*+(?:\2|\n|$))(?:\2\2|(?!\2)(?:\\.|[^\n]))+""",
    rf"""([?&][\w.%\[-]{{0,40}}?{NAME}(?:\]|%5D)?=)(?!\*+(?:[\s"'#&]|$))[^\s"'#&]+""",
    rf"""(<[\w:.-]{{0,40}}?{NAME}>)(?!\*+<)[^<\n]+""",
    rf"""((?<![?&\w.-])[\w.-]{{0,99}}?{NAME}(?:\\?["']\]?)?[^\S\n]*(?:=>|:=|[:=])[^\S\n]*)(?!\*+(?:[\s"'),;}}]|&[\w.%\[\]-]+=|$))(?!\\?["'])[^\s][^\n]*""",
    r"""(\b[a-z][a-z0-9+.-]{0,30}://[^\s:/@\[]*:)(?!\*+@)(?!\d{1,5}(?:[/"',?#)\s]|$))[^\s"<>]+(?=@)""")]
# In a form, "&" ends a value. Not so after a colon. pwd is a password there, never a folder.
AFTER_COLON = re.compile(rf"""({NAME}(?:\\?["']\]?)?[^\S\n]*(?:=>|:=?)[^\S\n]*)(?!\*+(?:[\s"'),;}}@&]|$))(?!\\?["'])[^\s][^\n]*""", re.I)
FIELD = re.compile(rf"""({NAME.replace(r"(?!\s*=\s*/)", "")}[\w.%\[\]-]*\s*=).+""", re.I)
SECRETS += [("a password or key", look) for look in VALUES]

# The patterns above miss some forms, whatever they are. So this one only finds the lines that a person has to look at, and is broad on purpose:
# a word for something secret, without asking what follows, and stars, which can also have replaced too little or too much.
LOOK = re.compile(r"""\*{4}|(?<!by)(?<!com)pass(?!ed\b|es\b|ing\b|ive|age|enger|port)|(?:kenn|pass)wort|contrase|senha|parola|mot[ ]de[ ]passe|пароль|كلمة[ ](?:ال)?(?:مرور|سر)|密码|パスワード|비밀번호
    |pwd|psk|\bpin\b|\botp\b|secret|token|credential|\bcreds?\b|key\W{0,8}[:=]|[_-]key|(?:api|access|private|encryption)[ ]?key|cookie|sess(?:ion)?[ _-]?id|bearer|jwt
    |authori[sz]ation|\bauth\b|auth[_-]|\bhash|\bsalt\b|signature|\bsig=|community|[$][\w-]{1,12}[$]|\bAKIA|\bAIza|\beyJ|\bbasic\s+[\w+/=]{6}
    |(?<![a-z])(?:pw|pswd|mdp|clave)(?![a-z])|(?<![0-9a-f])[0-9a-f]{32}
    |scram-sha|\{s?(?:sha|md5)|\{crypt|github_pat|\bgl[a-z]{2,6}-\w|\bsk-\w|\b[rs]k_\w|\bnpm_\w|webhook|hooks[.]slack
    |(?<!\S)(?:-u|--user|--proxy-user)\b|(?<!\S)-p[^\s\d]|[^\s/:@]{1,60}[:/][^\s/@]{1,200}@|//[^\s/@]{1,200}@""", re.I | re.X)
# Most keys are long and mix digits, large and small letters. This also finds those of a service that nobody listed here.
PICTURED = re.compile(r"(\bdata:image/[\w.+-]{1,20};base64,)([\w+/=]{40,})", re.I)      # a page's source can hold thousands of such lines
RANDOM = re.compile(r"(?<!\w)(?=\w*[0-9])(?=\w*[A-Z])(?=\w*[a-z])\w{20,}")


@dataclass
class Draft:
    number: int = 0
    title: str = ""
    target: str = ""            # the address where the bug is
    severity: str = ""
    weakness: str = ""          # as in Program.weaknesses
    summary: str = ""
    steps: str = ""
    impact: str = ""
    evidence: str = ""
    answers: dict = field(default_factory=dict)     # to the program's own questions
    issue: str = ""             # the scanner's words that it began with
    given: str = ""             # the steps that Valcon filled in, which alone are no report
    state: str = "draft"        # draft, sending, sent
    sent: str = ""              # its number on the platform, if Valcon knows it
    day: str = ""               # on which it was sent
    changed: str = ""
    pictures: list = field(default_factory=list)    # names in the workspace's screenshots, which the hunter adds on the platform's page


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def every(folder):
    """The reports in a workspace, the one that was changed last first."""
    found = []
    for path in (folder / FOLDER).glob("*.json"):
        if path.stem.isdigit():
            try:
                found.append(load(folder, int(path.stem)))
            except ScopeError:
                continue
    return sorted(found, key=lambda d: d.changed, reverse=True)


def load(folder, number):
    try:
        saved = json.loads((folder / FOLDER / f"{number:03d}.json").read_text())
        d = Draft(**{k: saved[k] for k in Draft.__dataclass_fields__ if k in saved})
        if not all(isinstance(getattr(d, k), str) for k in Draft.__dataclass_fields__ if k not in ("number", "answers", "pictures")) or not isinstance(d.answers, dict) or not isinstance(d.pictures, list):
            raise ValueError("it is not a report")
        d.number, d.answers, d.pictures = number, {str(k): str(v) for k, v in d.answers.items()}, [str(n) for n in d.pictures]
        return d
    except (OSError, ValueError, TypeError, KeyError) as e:
        raise ScopeError(f"This report can't be read: {line(e)}") from None


def save(folder, d):
    """Keep a report. A new one gets the next number."""
    place = folder / FOLDER
    place.mkdir(mode=0o700, exist_ok=True)
    d.number = d.number or max((int(p.stem) for p in place.glob("*.json") if p.stem.isdigit()), default=0) + 1
    d.changed = now()
    tmp = place / f"{d.number:03d}.new"
    tmp.write_text(json.dumps(asdict(d), indent=1, ensure_ascii=False))
    tmp.replace(place / f"{d.number:03d}.json")
    return d


def delete(folder, d):
    (folder / FOLDER / f"{d.number:03d}.json").unlink(missing_ok=True)


def from_issue(i):
    """A report that begins with what a scan reported. It still lacks what only the hunter can say."""
    steps = f"1. Open {i['at']}\n2. "
    shown = mask("\n".join([*i["shown"], *i.get("matched", [])]))
    return Draft(title=line(f"{i['title']} on {i['host']}", 200), target=i["at"], severity=i["severity"] if i["severity"] in SEVERITIES else "",
                 summary=i["about"], steps=steps, given=steps, evidence=shown, issue=line(f"{i['title']} ({i['check']})", 300))


def held(text):
    """The kinds of secrets that a text seems to hold."""
    return list(dict.fromkeys(what for what, look in SECRETS if look.search(text)))


def alike(one, two):
    """Whether two paragraphs look like entries of the same list."""
    begins = [p[0].strip()[0] for p in (one, two)]
    return len(one) == len(two) and (begins[0] == begins[1] if not all(c.isalnum() for c in begins) else max(len(x.split()) for x in one + two) < 4)


def to_look_at(text):
    """The lines of a text that can hold something secret, each with what stands below it, up to the next empty line. If that is less than three lines, the next paragraph too,
    and those after it that look the same, because a list can have an empty line after each entry.
    """
    text = PICTURED.sub(lambda m: f"{m[1]}[{len(m[2])} characters of a picture]", text)
    lines, found = text.split("\n"), set()
    parts, start = [], None       # where each paragraph begins and ends
    for n, row in enumerate([*lines, ""]):
        if row.strip():
            start = n if start is None else start
        elif start is not None:
            parts.append((start, n))
            start = None
    ends = list(range(len(parts)))      # with which paragraph the list of each one ends
    for k in reversed(ends[:-1]):
        if alike(lines[slice(*parts[k])], lines[slice(*parts[k + 1])]):
            ends[k] = ends[k + 1]
    part, last = 0, 0
    for _, look in SECRETS:      # these also know keys that no word tells
        for m in look.finditer(text):
            first = text.count("\n", 0, m.start())
            found.update(range(first, first + m[0].count("\n") + 1))
    for n, row in enumerate(lines):
        # also as a browser or a server reads it: &quot;password&quot;, p%61ssword, and letters that only look like others
        if any(LOOK.search(unicodedata.normalize("NFKC", x)) or RANDOM.search(x) for x in dict.fromkeys((row, html.unescape(row), unquote(row), unquote(html.unescape(row))))):
            while parts[part][1] <= n:
                part += 1
            below, to = parts[part][1] - n - 1, part
            while below < 3 and to + 1 < len(parts):
                to += 1
                below += parts[to][1] - parts[to][0]
            to = ends[to]
            found.update(range(max(n, last), parts[to][1]))
            last = max(last, parts[to][1])
    return [lines[n] for n in sorted(found) if lines[n].strip()]


def mask_body(text):
    """The same for what a request sends: a form, or an address with one. There, a value ends at the next & and nowhere else."""
    if "\n" in text.rstrip("\r\n"):
        return mask(text)
    for look in (QUOTED, ELEMENT, LOGIN, AFTER_COLON):      # these can hold a & themselves
        text = look.sub(r"\1********", text)
    return "&".join(mask(FIELD.sub(r"\1********", part)) for part in text.split("&"))


def mask(text):
    """Stars in place of the passwords and keys that a server gave away. A report travels, and they may still work."""
    for look in VALUES:
        text = look.sub(r"\1********", text)
    for what, look in SECRETS:
        if what not in ("a cookie", MAYBE) and look not in VALUES:      # a cookie's name says something, so the tester covers that by hand
            text = look.sub("********", text)
    return text


def pictures(folder):
    """The pictures and recordings that were taken on this workspace's desktop, the newest first."""
    try:
        found = [(p.stat().st_mtime, p.name) for p in (folder / PICTURES).iterdir() if p.is_file() and not p.is_symlink() and not p.name.startswith(".")]
    except OSError:
        return []
    return [name for _, name in sorted(found, reverse=True)]


def host_of(target):
    """The host of an address that the hunter typed, as the scope check wants it, or raise ScopeError."""
    text = target.strip().split()[0] if target.strip() else ""
    if not text:
        raise ScopeError("Say where the bug is")
    host, _port, _path = split(text)
    return Target(host).text


def asset(target, entries):
    """The program's own entry that a target belongs to, the most exact one, or None."""
    exact = next((e for e in entries if e.inside and e.text.strip().lower() == target.strip().lower()), None)
    if exact:
        return exact
    try:
        host = parse_host(host_of(target))
    except (ScopeError, IndexError, ValueError):
        return None
    best = None
    for e in entries:
        if not e.inside or e.kind in OTHERS:
            continue
        for word in re.split(r"[\s,;]+", clean(e.text).lower()):
            try:
                name, _port, path = split(word)
                hit = not path and matches(host, ascii_name(name))
            except (ScopeError, ValueError):
                continue
            if hit and (best is None or len(name.removeprefix("*.")) > best[0]):
                best = len(name.removeprefix("*.")), e
    return best and best[1]


def words(text):
    return {w for w in re.findall(r"[a-z]{4,}", text.lower())} - {"with", "that", "this", "from", "without", "missing", "security", "vulnerability", "issues", "reports", "other"}


def check(d, program, scope, others=()):
    """(what is missing before it can be sent, what to think about first). others are titles of the hunter's other reports to this program."""
    missing, hints = [], []
    a = asset(d.target, program["entries"])
    if len(d.title.strip()) < 8:
        missing.append("A title that names the bug and the place")
    if not d.target.strip():
        missing.append("Where the bug is")
    elif not (a and a.kind in OTHERS):
        try:
            scope.check(host_of(d.target))
        except (ScopeError, IndexError, ValueError):
            hints.append("Valcon can't confirm that this target is in scope. Compare it with the program's page.")
    if len(d.steps.strip()) < 20 or d.steps.strip() == d.given.strip():
        missing.append("The steps that show the bug, so that anyone can repeat them")
    if len(d.impact.strip()) < 20:
        missing.append("What an attacker gains from it")
    if d.severity not in SEVERITIES:
        missing.append("How serious it is")
    if "weakness" in program["needs"] and not d.weakness:
        missing.append("The kind of weakness, which this program requires")
    if "asset" in program["needs"] and not (a and a.number):
        missing.append("A target from the program's own list, which this program requires")
    missing += [f"An answer to: {q['label']}" for q in program["questions"] if q["required"] and not d.answers.get(q["id"], "").strip()]
    text = "\n".join((d.title, whole(d, program["key"]), *d.answers.values()))
    if (most := LONGEST.get(program["key"])) and len(text) > most:
        missing.append(f"A shorter text. {program['platform']} takes {most:,} characters")
    hints += [f"The text seems to hold {what}. Replace it with stars if it is real." for what in held(text)]
    if a and a.most in SEVERITIES and d.severity in SEVERITIES and SEVERITIES.index(d.severity) < SEVERITIES.index(a.most):
        hints.append(f"The program accepts at most {a.most} for {line(a.text, 80)}.")
    if a and a.pays is False:
        hints.append(f"The program pays no bounty for {line(a.text, 80)}.")
    name = next((n for number, n in program["weaknesses"] if number == d.weakness), "")
    about = words(f"{d.title} {name}")
    for title, *_ in program["unwanted"]:
        if (w := words(title)) and len(w & about) * 2 >= len(w):
            hints.append(f"The program doesn't reward this: {line(title, 160)}. Check whether yours is one of them.")
    for other in others:
        if d.title.strip() and difflib.SequenceMatcher(None, d.title.lower(), other.lower()).ratio() > .72:
            hints.append(f"You already have a similar report: {line(other, 120)}")
            break
    return missing, hints


def whole(d, key=""):
    """The text of a report in the form that the platform's own page asks for. HackerOne has a field of its own for the impact."""
    parts = [("Summary", d.summary), ("Where", f"`{d.target.strip().replace('`', '%60')}`" if d.target.strip() else ""), ("Steps to reproduce", d.steps), ("Evidence", fence(d.evidence))]
    if key != "hackerone":
        parts.insert(3, ("Impact", d.impact))
    if not key:     # a platform has a field for it, an email doesn't
        parts.insert(1, ("Severity", d.severity.capitalize()))
    return "\n\n".join(f"## {name}\n\n{text.strip()}" for name, text in parts if text.strip())


def fence(text):
    """Text that is shown letter by letter. The fence is longer than any inside it, so nothing in the text can end it."""
    if not text.strip():
        return ""
    ticks = "`" * max(3, 1 + max((len(m) for m in re.findall(r"`+", text)), default=0))
    return f"{ticks}\n{text.strip()}\n{ticks}"


def fields(d, program):
    """What HackerOne's API takes, without the program's name."""
    found = {"title": d.title.strip(), "vulnerability_information": whole(d, "hackerone"), "impact": d.impact.strip(), "severity_rating": d.severity}
    if d.weakness.isdigit():
        found["weakness_id"] = int(d.weakness)
    if (a := asset(d.target, program["entries"])) and a.number.isdigit():
        found["structured_scope_id"] = int(a.number)
    if answers := [{"custom_field_attribute_id": int(q["id"]), "value": d.answers[q["id"]].strip()} for q in program["questions"] if d.answers.get(q["id"], "").strip()]:
        found["custom_field_values"] = answers
    return found


def send(folder, d, program, platform):
    """Submit a report, once. If the connection breaks on the way it stays in the state "sending", because it may have arrived."""
    (folder / FOLDER).mkdir(mode=0o700, exist_ok=True)
    lock = hold(folder / FOLDER / ".lock", "This report is being sent by another window.")
    try:
        if load(folder, d.number).state != "draft":
            raise ScopeError("This report was sent already, or it may have been. Look at your reports on the platform's page.")
        d.state, d.day = "sending", datetime.date.today().isoformat()
        save(folder, d)
        try:
            d.sent = platform.send(program["number"], fields(d, program))
        except Unsure:
            raise
        except PlatformError:       # a plain no, so it was not taken
            d.state, d.day = "draft", ""
            save(folder, d)
            raise
        d.state = "sent"
        save(folder, d)
    finally:
        lock.close()
    return d.sent


def settle(folder, d, arrived, number=""):
    """The hunter has looked, or has sent the text by hand."""
    d.state, d.sent = ("sent", number) if arrived else ("draft", "")
    d.day = (d.day or datetime.date.today().isoformat()) if arrived else ""
    save(folder, d)
