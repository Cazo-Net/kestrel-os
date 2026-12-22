"""What the assistant knows about Valcon itself.

Each .md file in the knowledge folder is one subject: a title, a line of keywords, then the
text. The best matches for a question go to the model with it. Any package can add files.
"""
import re
from pathlib import Path

from . import tools

FOLDER = Path("/usr/share/valcon-ai/knowledge")
TEMPLATES = Path("/usr/share/nuclei-templates")  # nuclei's checks describe thousands of CVEs
CVE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.I)


def words(text):
    return {w.rstrip("s") for w in re.findall(r"[a-z0-9]{3,}", text.lower())}


def topics(folder=FOLDER):
    found = []
    for path in sorted(folder.glob("*.md")):
        title, keywords, body = path.read_text().split("\n", 2)
        found.append((title.lstrip("# "), words(title + " " + keywords.partition(":")[2]), body.strip()))
    return found


def lookup(question, folder=FOLDER, limit=2):
    """Return the text of the subjects that best match a question."""
    asked = words(question)
    scored = [(len(asked & keys), title, body) for title, keys, body in topics(folder)]
    best = sorted((s for s in scored if s[0]), key=lambda s: -s[0])[:limit]
    return "\n\n".join(f"{title}:\n{body}" for _, title, body in best)


def cves(text):
    """CVE numbers in a text, in capitals."""
    return list(dict.fromkeys(c.upper() for c in CVE.findall(text)))


def record(number):
    """What this computer's own records say about a CVE, or nothing."""
    for path in sorted(TEMPLATES.glob(f"*/cves/{number[4:8]}/{number}.yaml")):
        info = re.split(r"^(?!info:)[a-z-]+:", path.read_text(errors="replace").partition("\ninfo:")[2], flags=re.M)[0]
        keep = re.split(r"^  (?=[a-z-]+:)", info, flags=re.M)
        fields = [f.strip() for f in keep if f.startswith(("name:", "severity:", "description:", "impact:", "remediation:"))]
        return f"Record of {number}:\n" + "\n".join(fields)[:1800] + f"\nnuclei can check for it: option id={number}"
    return ""


def cve(number):
    """The note about a CVE for the model."""
    return record(number) or (f"There is no record of {number} on this computer. Say that you cannot confirm what it is, "
            "do not describe it, and point the user to https://nvd.nist.gov.")


def tool_list():
    """The tools on this system, from the same table that decides what may run."""
    run = [f"- {n}: {t.purpose} Options: {t.usage()}" for n, t in tools.TOOLS.items() if tools.installed(n)]
    hand = [f"- {n}: {p}" for n, p in tools.MANUAL.items() if tools.installed(n)]
    text = "You can suggest these with run_tool:\n" + "\n".join(run) if run else \
        "None of the scanning tools are installed on this system."
    return text + ("\nThe tester runs these by hand:\n" + "\n".join(hand) if hand else "")
