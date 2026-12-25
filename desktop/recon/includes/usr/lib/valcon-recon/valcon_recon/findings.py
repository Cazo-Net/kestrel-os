"""The confirmed findings: what the tester writes about each weakness, and what is still missing in it. No window code here.

They are kept in findings.json, which Valcon AI writes to as well. A finding from there, or from an earlier Valcon, lacks
the newer parts.
"""
import datetime
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
from pathlib import Path

from valcon_ai.engagement import SEVERITIES, Damaged
from valcon_ai.text import clean, line
from valcon_apps import sandbox

from .drafts import PICTURES, held, mask, mask_body
from .drafts import to_look_at as to_look_at_in

LONGEST = 8000      # characters in one text
LAST = "findings.last"
CHECKED = "findings.checked"        # marks of the lines and pictures that the tester has looked at before the report was made
PICTURE = "Picture"
BIGGEST = 200_000_000       # bytes of a picture's file
KINDS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")      # pictures that the report can show
MOST = 1500         # pixels on the longer side of a picture in the report
# What the tester writes: (key, its name, what belongs in it, the height of its field)
TEXTS = (("about", "What is wrong", "Which part is weak, and why. One or two sentences.", 96),
         ("impact", "Why it matters", "What someone could do with it, and what that means for the company. Managers read this.", 96),
         ("steps", "How to repeat it", "1. Open https://...\n2. The page shows ...", 110),
         ("proof", "Proof", "The answer that shows it. Cover passwords and personal data.", 96),
         ("fix", "How to fix it", "What to change, and how to check that it worked.", 96),
         ("refs", "References", "CVE or CWE numbers and links, one on each line. Optional.", 64))


def every(space):
    """The findings, each with its number. The client's tickets name the number, so it stays when others come or go."""
    found = [dict(f) for f in space.findings()]
    last = max([last_number(space), *(f["id"] for f in found if isinstance(f.get("id"), int))])
    for f in found:
        if not isinstance(f.get("id"), int):
            f["id"] = last = last + 1
    return found


def last_number(space):
    """The highest number that a removed finding had. No other finding gets it."""
    try:
        return int((space.folder / LAST).read_text())
    except (OSError, ValueError):
        return 0


def ranked(space):
    """The findings in the order in which they need work: the open ones first, and the most serious first."""
    return sorted(every(space), key=lambda f: (bool(f.get("fixed")), SEVERITIES.index(f["severity"])))


def put(space, number, finding):
    """Replace the finding with this number, or remove it if finding is None. Returns it as it was."""
    found = every(space)
    at = next((i for i, f in enumerate(found) if f["id"] == number), None)
    if at is None:
        raise ValueError("This finding is no longer there. Someone removed it.")
    before, last = found[at], max(last_number(space), *(f["id"] for f in found))
    if finding and "from" in before:
        finding = finding | {"from": before["from"]}      # a scan can have changed it while the form was open
    found[at:at + 1] = [finding | {"id": number}] if finding else []
    if not finding:
        (space.folder / LAST).write_text(str(last))
    space.write_findings(found)
    space.log("finding changed" if finding else "finding removed", number=number, **({"finding": finding} if finding else {}))
    return before


def words(values):
    """The tester's texts in the form in which they are kept, with their line breaks. Raises ValueError if one is too long."""
    kept = {key: clean(values.get(key, "")).strip() for key, *_ in TEXTS}
    for key, name, *_ in TEXTS:
        if len(kept[key]) > LONGEST:
            raise ValueError(f"“{name}” has {len(kept[key]):,} characters, and {LONGEST:,} fit. Shorten it to the part that matters.")
    return kept


def by_hand(space, values):
    """A finding that no scan reported. The tester's own proof takes the place of a run's output."""
    severity, title = values["severity"], line(values["title"], 250)
    if severity not in SEVERITIES:
        raise ValueError("Say how serious it is.")
    if not title:
        raise ValueError("Give it a title.")
    if not values["target"].strip():
        raise ValueError("Say where it is.")
    target = space.scope.check(values["target"].strip())
    return {"title": title, "severity": severity, "target": target.text, "run": 0, "evidence": "", **words(values)}


def kind(issue):
    """What several results can have in common."""
    return [issue["check"], issue["title"], issue["at"]]


def shown(issue):
    """What a check saw: what it read there, and the names of its parts that matched, such as each missing header."""
    return [*issue["shown"], *issue.get("matched", [])]


def origin(issue):
    """What tells the same result in a later scan. What it showed is only a digest, because it can hold a password."""
    return [*kind(issue), hashlib.sha256("\n".join(sorted(issue["shown"])).encode()).hexdigest()[:16]]


def alone(issue, issues):
    """Whether it is the only result of its kind."""
    return sum(kind(i) == kind(issue) for i in issues) == 1


def source(origin, only):
    """What a finding keeps about a result. only says that there was no other of its kind, so it can show something else next time."""
    return [*origin, "alone"] if only else list(origin)


def several(space, kind):
    """A second result of this kind came. From now on, only what a result showed tells whether it is the confirmed one."""
    try:
        found = space.findings()
    except Damaged:
        return
    kept = [f | {"from": [[*o, ""][:4] if o[:3] == kind else o for o in f["from"]]} if "from" in f else f for f in found]
    if kept != found:
        space.write_findings(kept)


def results(f, issues):
    """Those of a scan's issues that this finding came from. An earlier Valcon didn't write that down, so its place, evidence and title tell.

    A result can show something else in each scan, such as a date. If it was and is the only one of its kind, it is still the same.
    """
    if "from" in f:
        near = [i for i in issues if any(kind(i) == o[:3] for o in f["from"])]      # few, because this runs for every new result
        exact, kinds = [o[:4] for o in f["from"]], [o[:3] for o in f["from"] if len(o) != 4]
        return [i for i in near if origin(i) in exact or kind(i) in kinds and alone(i, near)]
    if not f.get("run"):
        return []

    def shows(i):
        return any(re.search(rf"(?<![\w.:/-]){re.escape(x)}(?![^\s\"',}}\]])", f["evidence"], re.I) for x in (i["at"], i["check"]))
    found = [i for i in issues if f["target"] == join(i["host"], i["port"]) and shows(i)]
    return [i for i in found if i["title"] == f["title"]] or found


def join(host, port):
    if not port:
        return host
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def path(address):
    """What comes after the host in a web address, or an empty text."""
    return "/" + address.split("://", 1)[1].partition("/")[2] if "://" in address else ""


def first_step(issue):
    """How to see again what a check saw. A plain request is an address to open. For any other, the command says it exactly."""
    asked, at = issue.get("repeat", ""), issue["at"]
    if asked.endswith("…"):     # it was too long to keep, and a part of it does not work
        return ""
    plain = re.fullmatch(r"curl -X 'GET'(?: -d '')?((?: -H '[^']*')*) '[^']*'", asked)
    own = plain and [h for h in re.findall(r"-H '([^:']*)", plain[1]) if h.lower() not in ("accept", "accept-language", "user-agent", "connection")]
    dots = re.search(r"/(?:\.|%2e){1,2}(?:/|$)", path(at), re.I)      # browsers and curl shorten such an address before they send it
    if "://" in at and not dots and (not asked or plain and not own):
        return f"1. Open {at}"
    if asked:
        asked = asked.replace("curl ", "curl --path-as-is ", 1) if dots else asked
        return "1. Run: " + re.sub(r"((?:-d|--data[a-z-]*) )?'((?:'\\''|[^'])*)'", lambda m: f"{m[1] or ''}'{(mask_body if m[1] or '://' in m[2] else mask)(m[2])}'", asked)      # each part by itself, so that the command stays whole
    return ""


def missing(f):
    """What a client would ask about this finding."""
    out = [name for key, name in (("about", "what is wrong"), ("impact", "why it matters"), ("fix", "how to fix it"))
           if not f.get(key, "").strip() and (key == "about" or f["severity"] != "info")]
    shown = f["severity"] == "info" and (f.get("proof", "").strip() or f.get("pictures"))       # enough for a remark
    if not f.get("steps", "").strip() and not shown:
        out.append("how to repeat it")
    return out


def printed(f):
    """The finding as the report shows it. What the scan recorded, and the addresses, can't be changed by hand, so they are covered here."""
    return f | {"target": mask_body(f["target"]), "also": [mask_body(at) for at in f.get("also", [])], "evidence": mask(f.get("evidence", ""))}


def parts(f):
    """All texts of a finding that the report shows: (name, text)."""
    f = printed(f)
    return [("Title", f["title"]), ("Where", "\n".join((f["target"], *f["also"]))), ("What the scan recorded", f["evidence"]), *((name, f.get(key, "")) for key, name, *_ in TEXTS)]


def secrets(f):
    """The kinds of secrets that its texts seem to hold."""
    return held("\n".join(text for _, text in parts(f)))


def to_look_at(space, recon, summary):
    """What a person has to look at before the report goes out: lines that can hold something secret, and pictures.

    Returns [(number of the finding or 0, title, [(name of the text, line, its mark)])]. For a picture, the line is its name.
    """
    rest = [("Summary", summary), ("How the steps ended", "\n".join(map(str, recon.done.values()))), ("Written permission", space.scope.authorisation)]
    out = []
    for number, title, texts, shots in [*((f["id"], f["title"], parts(f), f.get("pictures", [])) for f in every(space)), (0, "The rest of the report", rest, [])]:
        rows = [(name, row, mark_of(number, name, row)) for name, text in texts for row in to_look_at_in(clean(text))]
        for n in shots:
            try:
                with opened(space.folder / PICTURES / Path(n).name) as f:
                    shown = hashlib.file_digest(f, "sha256").hexdigest()
            except OSError:
                shown = ""
            rows.append((PICTURE, n, mark_of(number, PICTURE, n, shown)))
        if rows:
            out.append((number, title, rows))
    return out


def mark_of(*what):
    return hashlib.sha256(json.dumps(what, ensure_ascii=False).encode()).hexdigest()


def not_checked(space, looked):
    """Of to_look_at(), what the tester has not seen yet."""
    try:
        seen = set((space.folder / CHECKED).read_text().split())
    except (OSError, ValueError):
        seen = set()
    out = [(number, title, [r for r in rows if r[2] not in seen]) for number, title, rows in looked]
    return [f for f in out if f[2]]


def set_checked(space, looked):
    marks = [mark for *_, rows in looked for *_, mark in rows]
    (space.folder / CHECKED).write_text("\n".join(marks))
    space.log("report checked for secrets", lines=len(marks))


def doubts(f, recon):
    """What to look at before the report goes out, in short sentences."""
    out = []
    if lacks := missing(f):
        out.append("Still missing: " + ", ".join(lacks) + ".")
    if shown := secrets(f):
        out.append(f"It seems to show {' and '.join(shown)}. Cover it if it is real.")
    if f.get("fixed") and recon.started and recon.started > f["fixed"] and \
            (results(f, recon.issues) or any(kind(i) == o[:3] for i in recon.issues for o in f.get("from", []))):      # it can show something else now
        out.append("It is marked as fixed, but the last scan reported it again.")
    if f.get("pictures") and (gone := [n for n in f["pictures"] if n not in pictures(recon.space.folder)]):
        out.append("No longer there: " + ", ".join(line(n, 80) for n in gone) + ".")
    return out


# Pictures

def pictures(folder):
    """The pictures in the client's folder that a report can show, the newest first."""
    try:
        found = [(p.stat().st_mtime, p.name) for p in (folder / PICTURES).iterdir() if p.suffix.lower() in KINDS and p.is_file() and not p.is_symlink()]
    except OSError:
        return []
    return [name for _, name in sorted(found, reverse=True)]


def bring(space, path):
    """Copy a picture into the client's folder. Returns its name there."""
    if path.suffix.lower() not in KINDS:
        raise ValueError("Choose a picture: PNG, JPEG, WebP or BMP.")
    shelf = space.folder / PICTURES
    shelf.mkdir(mode=0o700, exist_ok=True)
    n, target = 1, shelf / path.name
    while target.exists() or target.is_symlink():
        n += 1
        target = shelf / f"{path.stem}-{n}{path.suffix}"
    shutil.copyfile(path, target)
    target.chmod(0o600)
    with open(target, "rb") as f:
        space.log("picture added", file=target.name, sha256=hashlib.file_digest(f, "sha256").hexdigest())
    return target.name


def opened(path):
    """A picture's file, or raise OSError. A program of the client can have put a pipe, a link or something huge in its place."""
    f = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC), "rb")      # without waiting for a pipe
    about = os.fstat(f.fileno())
    if not stat.S_ISREG(about.st_mode) or about.st_size > BIGGEST:
        f.close()
        raise OSError(f"{path.name} is no usual picture")
    return f


def pixels(path):
    """Open a picture in a sandbox, because it can come from anywhere, and return (width, height, RGB). Raises ValueError."""
    problem = ValueError(f"The picture {line(path.name, 80)} can't be read.")
    try:
        with opened(path) as f:
            done = subprocess.run(sandbox.wrap(["/usr/bin/python3", "-I", "-c", WORKER, str(MOST)]), stdin=f, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        raise problem from None
    head = re.match(rb"(\d{1,4}) (\d{1,4})\n", done.stdout[:16])
    if done.returncode or not head:
        raise problem
    w, h, data = int(head[1]), int(head[2]), done.stdout[head.end():]
    if not (0 < w <= MOST and 0 < h <= MOST and len(data) == w * h * 3):
        raise problem
    return w, h, data


WORKER = """
import resource, sys
resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))
resource.setrlimit(resource.RLIMIT_CPU, (50, 50))
from PySide6.QtCore import QBuffer, QByteArray, QSize, Qt
from PySide6.QtGui import QImage, QImageReader, QPainter
most = int(sys.argv[1])
buffer = QBuffer()
buffer.setData(QByteArray(sys.stdin.buffer.read()))
buffer.open(QBuffer.OpenModeFlag.ReadOnly)
reader = QImageReader(buffer)
reader.setDecideFormatFromContent(True)
reader.setAutoTransform(True)
image = reader.read()
if image.isNull():
    sys.exit(1)
if max(image.width(), image.height()) > most:
    size = image.size().scaled(most, most, Qt.AspectRatioMode.KeepAspectRatio).expandedTo(QSize(1, 1))
    image = image.scaled(size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
flat = QImage(image.size(), QImage.Format.Format_RGB888)
flat.fill(Qt.GlobalColor.white)
paint = QPainter(flat)
paint.drawImage(0, 0, image)
paint.end()
w, h, step, raw = flat.width(), flat.height(), flat.bytesPerLine(), bytes(flat.constBits())
sys.stdout.buffer.write(b"%d %d\\n" % (w, h) + b"".join(raw[y * step:y * step + w * 3] for y in range(h)))
"""


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")
