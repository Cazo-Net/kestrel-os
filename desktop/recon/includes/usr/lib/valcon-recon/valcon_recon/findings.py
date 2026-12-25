"""The confirmed findings: what the tester writes about each weakness, and what is still missing in it. No window code here.

They are kept in findings.json, which Valcon AI writes to as well. A finding from there, or from an earlier Valcon, lacks
the newer parts.
"""
import datetime
import hashlib
import re
import shutil
import subprocess

from valcon_ai.engagement import SEVERITIES
from valcon_ai.text import clean, line
from valcon_apps import sandbox

from .drafts import PICTURES, SECRETS, mask

LONGEST = 8000      # characters in one text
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
    last = max((f["id"] for f in found if isinstance(f.get("id"), int)), default=0)
    for f in found:
        if not isinstance(f.get("id"), int):
            f["id"] = last = last + 1
    return found


def ranked(space):
    """The findings in the order in which they need work: the open ones first, and the most serious first."""
    return sorted(every(space), key=lambda f: (bool(f.get("fixed")), SEVERITIES.index(f["severity"])))


def put(space, number, finding):
    """Replace the finding with this number, or remove it if finding is None."""
    found = every(space)
    at = next((i for i, f in enumerate(found) if f["id"] == number), None)
    if at is None:
        raise ValueError("This finding is no longer there. Someone removed it.")
    found[at:at + 1] = [finding | {"id": number}] if finding else []
    space.write_findings(found)
    space.log("finding changed" if finding else "finding removed", number=number, **({"finding": finding} if finding else {}))


def words(values):
    """The tester's texts in the form in which they are kept, with their line breaks."""
    return {key: clean(values.get(key, "")).strip()[:LONGEST] for key, *_ in TEXTS}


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


def origin(issue):
    """What tells the same issue in a later scan."""
    return [issue["check"], issue["title"], issue["at"]]


def path(address):
    """What comes after the host in a web address, or an empty text."""
    return "/" + address.split("://", 1)[1].partition("/")[2] if "://" in address else ""


def first_step(issue):
    """How to see again what a check saw. A plain request is an address to open. For any other, the command says it exactly."""
    asked, at = issue.get("repeat", ""), issue["at"]
    plain = re.fullmatch(r"curl -X 'GET'(?: -d '')?((?: -H '[^']*')*) '[^']*'", asked)
    own = plain and [h for h in re.findall(r"-H '([^:']*)", plain[1]) if h.lower() not in ("accept", "accept-language", "user-agent", "connection")]
    dots = re.search(r"/(?:\.|%2e){1,2}(?:/|$)", path(at), re.I)      # browsers and curl shorten such an address before they send it
    if "://" in at and not dots and (not asked or plain and not own):
        return f"1. Open {at}"
    if asked:
        return "1. Run: " + mask(asked.replace("curl ", "curl --path-as-is ", 1) if dots else asked)
    return ""


def missing(f):
    """What a client would ask about this finding."""
    out = [name for key, name in (("about", "what is wrong"), ("impact", "why it matters"), ("fix", "how to fix it"))
           if not f.get(key, "").strip() and (key == "about" or f["severity"] != "info")]
    if not any(f.get(k, "").strip() for k in ("steps", "proof")) and not f.get("pictures"):
        out.append("how to repeat it")
    return out


def secrets(f):
    """The kinds of secrets that its texts seem to hold."""
    text = "\n".join(str(f.get(k, "")) for k in ("title", "evidence", *(key for key, *_ in TEXTS)))
    return [what for what, look in SECRETS if look.search(text)]


def doubts(f, recon):
    """What to look at before the report goes out, in short sentences."""
    out = []
    if lacks := missing(f):
        out.append("Still missing: " + ", ".join(lacks) + ".")
    if held := secrets(f):
        out.append(f"It seems to show {' and '.join(held)}. Cover it if it is real.")
    if f.get("fixed") and recon.started and recon.started > f["fixed"] and any(origin(i) in f.get("from", []) for i in recon.issues):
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


def pixels(path):
    """Open a picture in a sandbox, because it can come from anywhere, and return (width, height, RGB). Raises ValueError."""
    problem = ValueError(f"The picture {line(path.name, 80)} can't be read.")
    try:
        with open(path, "rb") as f:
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
