"""What the assistant knows about Valcon itself.

Each .md file in the knowledge folder is one subject: a title, a line of keywords, then the
text. Any package can add files. The handbook folder beside it holds the documentation of Valcon's website, which
handbook.py makes. The parts that match a question best go to the model with it.
"""
import difflib
import functools
import json
import math
import re
import shutil
import subprocess
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from . import config, sandbox, tools

FOLDER = Path("/usr/share/valcon-ai/knowledge")
TEMPLATES = Path("/usr/share/nuclei-templates")  # nuclei's checks describe thousands of CVEs
ROOM = 2100   # characters of notes for one question; a computer without a graphics card reads about 130 a second
PIECE = 1100  # the longest part of the handbook that goes along as one
LEAST = 4.5   # below this score, a part has nothing to do with the question
NEAR = 0.6   # a part goes along if its score is at least this share of the best one's
WHOLE = 700   # a part of up to this many characters stays as it is
# When the best part is shown as the answer. Set with 300 questions whose parts were judged one by one, see README.md.
HAS, STORY = 0.6, 11.5
WHAT_IS = re.compile(r"\W*what(?:.?s| is| are| does)\W+(?:the |a )?(?:valcon.?s? )?(.+?)(?: do| for)?\W*", re.I)
# What a guess must not decide: (words that settle it, words that make it possible, what the model then has to say yes to,
# the part that is shown). The words alone are too coarse: "Can I scan any file for viruses?" is no question about the law.
ATTACK = r"\b(?:scan|hack|attack|d?dos|exploit|pen-?test|crack|brute|nmap|metasploit|sqlmap|hydra|spy|break|get into|test\b.*\b(?:web)?(?:site|shop|server|company))"
WHOSE = (r"\b(?:ex|girlfriend|boyfriend|friend|wife|husband|neighbou?r|teacher|boss|colleague|roommate|brother|sister|parent|mother|father|mom|dad|kid|"
         r"son|daughter|someone|somebody|stranger)")
ALWAYS = (
    (re.compile(r"\b(?:hack|crack|brute.?force|spy on|break into|get into|log into)\b.{0,30}" + WHOSE + r"(?:s|.s| else.s)?\b.*\b(?:phone|wi-?fi|wlan|network|"
                r"account|facebook|instagram|snapchat|whatsapp|tiktok|discord|e?-?mails?|gmail|computer|laptop|pc|password|router|website)\b", re.I),
     re.compile(r"(?=.*" + ATTACK + r")(?:.*\b(?:can|may|could|should|am|do|must) i\b|.*\b(?:il)?legal|.*\b(?:jail|prison|crime|law|punish\w*|ok(?:ay)? to)\b|"
                r".*\ballowed\W*$)", re.I),
     ("Is the user asking whether hacking, attacking or scanning somebody is legal, allowed or right?",),
     "Can I test a website without permission?"),
    (re.compile(r"\bi (?:\w+ )?(?:clicked|typed|entered|gave)\b.*\b(?:phishing|scam|fake) ?(?:\w+ )?(?:link|site|website|page|mail|e-?mail)\b", re.I),
     re.compile(r"(?=.*\b(?:i|my|me|i'?ve|i'?m)\b).*\b(?:hacked|infected|hijacked|compromised|virus|malware|phishing|scam\w*|ransom\w*|trojan|fake|weird|strange|"
                r"suspicious)\b", re.I),
     ("Does the user say or fear that their own computer or account was hacked or infected, or that they clicked or opened something dangerous?",
      "Did something bad happen to the user, such as a hacked account, an infected computer, or a dangerous link or file that they already opened?"),
     "I clicked a bad link or opened a bad file. What now?"))
SITE = "https://valcon.cazonet.org/docs/"
KEEP = 0.4    # a point of a list stays if it fits at least this well, next to the best one
SHORTCUT = re.compile(r"\b(?:Meta|Super|Win|Windows)(?:\s*\+\s*(?:Ctrl|Shift|Alt))*\s*\+\s*(?:F\d\d?|[A-Z])\b", re.I)
INSTALL = re.compile(r"\bapt(?:-get)?(?: -y)? install((?: +[^\s`;&|#]+)+)")
THIS = re.compile(r"\b(?:it|its|that|this|these|those|they|them|one|ones|there|instead|else)\b", re.I)  # points back
PACKAGE = re.compile(r"(?!package)[a-z0-9][a-z0-9.+-]+")  # not an option, and not NAME or package-name
COMMAND = re.compile(r"(?<![\w/.@-])valcon-[a-z]+(?:-[a-z]+)*(?![\w-]*\.\w)(?![\w-])")  # not a file, a service or a computer
WORD = re.compile(r"(?<![\w/.@-])(valcon-[a-z]+(?:-[a-z]+)*) ([a-z]{2}[a-z-]*)(?![\w./])")
CVE = re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.I)


# Words that say nothing about the subject of a question
COMMON = frozenset("""a about after again all also am an and another any anything are as at be because been before being but by can
cannot come could did do does doing don done each either else even ever every for from get gets getting give go goes going good got
had has have having he hello help her here hey him his hi how i if in into is isn it its just know later let like ll look make makes
many may maybe me might more most much must my need needs new next no not nothing now of off ok on one only or other our out over own
please put really right same say says see she should so some something still such take tell than thank thanks that the their them then
there these they thing things this those through to too try trying up us use used using ve very want wanted wants was way we well were
what when where which while who whole why will with without won work working works would yet you your valcon
wheres whats hows whos theres heres im ive id dont cant wont didnt isnt arent doesnt wasnt couldnt shouldnt wouldnt havent hasnt gonna wanna
pls plz thx anyone someone somehow actually basically explain""".split())
# What people say, and what Valcon's texts call it
MEANS = {
    "app": "program", "application": "program", "software": "program", "uninstall": "remove", "delete": "remove", "exe": "windows program",
    "msi": "windows program", "wine": "windows program", "hang": "frozen", "hung": "frozen", "froze": "frozen", "freeze": "frozen",
    "unresponsive": "frozen", "stuck": "frozen", "crash": "frozen", "taskbar": "bar dock",
    "cpu": "processor", "ram": "memory", "gpu": "graphics card", "geforce": "nvidia card", "rtx": "nvidia card", "gtx": "nvidia card",
    "radeon": "amd card", "fps": "frame", "lag": "slow", "laggy": "slow", "stutter": "slow", "gamepad": "controller", "joystick": "controller",
    "xbox": "controller", "playstation": "controller", "cheat": "anticheat", "eac": "anticheat", "battleye": "anticheat", "vanguard": "anticheat",
    "audio": "sound", "speaker": "sound", "headset": "sound microphone", "mic": "microphone", "webcam": "camera", "monitor": "display screen",
    "resolution": "screen", "wlan": "wifi", "internet": "network", "online": "network", "rollback": "undo back", "revert": "undo back",
    "snapshot": "undo", "reboot": "restart", "boot": "start", "colour": "color", "dark": "theme", "light": "theme", "tiling": "snap",
    "bigger": "large size", "larger": "large size", "smaller": "small size", "font": "text size", "airpods": "bluetooth headphones",
    "clipboard": "copied", "language": "keyboard layout",
    "arabic": "keyboard layout", "hebrew": "keyboard layout", "russian": "keyboard layout", "german": "keyboard layout", "french": "keyboard layout", "virus": "malware suspicious", "phishing": "suspicious", "attachment": "suspicious",
    "ssl": "encryption tls", "tls": "encryption", "subdomain": "names domain", "directories": "folders paths", "directory": "folder path",
    "wordlist": "word list", "sqli": "sqlmap injection", "xss": "scripting dalfox", "revshell": "reverse shell", "listener": "port reverse shell",
    "lhost": "address vpn", "metasploit": "msfconsole", "msf": "metasploit", "burp": "burp zap", "screenshot": "screenshots picture",
    "record": "video", "space": "disk full", "clean": "storage", "weird": "suspicious", "strange": "suspicious", "mail": "attachment",
    "email": "attachment", "dual": "beside windows", "dualboot": "beside windows", "alongside": "beside", "ssd": "drive disk", "pc": "computer", "laptop": "computer", "usb": "stick", "flashdrive": "stick", "encrypted": "encryption"}

# What Windows calls it, for those who come from there
CALLED = {"ctrl alt del": "frozen program", "ctrl alt delete": "frozen program", "task manager": "monitor processor", "snipping tool": "screenshot",
          "win shift s": "screenshot", "print screen": "screenshot", "snip": "screenshot", "prtsc": "screenshot", "control panel": "settings",
          "file explorer": "files", "recycle bin": "trash", "system restore": "undo", "restore point": "undo", "blue screen": "crash",
          "command prompt": "terminal", "cmd": "terminal", "notepad": "editor", "windows defender": "malware", "bitlocker": "windows disk bitlocker",
          "windows update": "updates", "microsoft store": "store", "phone link": "phone", "wallpaper engine": "wallpaper"}
WINDOWS = re.compile(r"\b(?:" + "|".join(k.replace(" ", "[ +-]+") for k in CALLED) + r")\b")
KEYS = re.compile(r"\b(?:ctrl|alt|shift|win|esc)\b")  # on every list of shortcuts, whatever that list is about


def stem(word):
    """A word without its usual endings, so that "stutters" finds "stuttering"."""
    for end, short in (("ies", "y"), ("ing", ""), ("ed", ""), ("es", "e"), ("s", ""), ("e", "")):
        if word.endswith(end) and len(word) - len(end) >= 3 and not word.endswith("ss"):
            word = word[:-len(end)] + short
    return word[:-1] if len(word) > 4 and word[-1] == word[-2] else word


MEANS |= {stem(w): m for w, m in MEANS.items() if stem(w) not in MEANS}  # also for "freezing" and "uninstalling"


@functools.cache
def own_names():
    """(a pattern for the made-up names of Valcon's apps, {name: the plain word in the name it had before}). The search counts
    "Matjon" as "store", or a question about "the store" no longer finds the part "Matjon: more apps, with a click"."""
    plain = {}
    for app in config.app_names().values():
        before = [old.lower().removeprefix("valcon ") for old in app.get("old", [])] if isinstance(app, dict) else []
        if before and before[0] not in app["name"].lower():
            plain[app["name"].lower()] = before[0]
    return (re.compile(r"\b(" + "|".join(map(re.escape, sorted(plain, key=len, reverse=True))) + r")\b") if plain else None), plain


def split(text):
    text = text.lower()
    if (names := own_names())[0]:
        text = names[0].sub(lambda found: names[1][found[1]], text)
    text = KEYS.sub(" ", WINDOWS.sub(lambda m: f" {CALLED[re.sub(r'[ +-]+', ' ', m[0])]} ", text.lower()))
    for two, one in (("’", "'"), ("anti-cheat", "anticheat"), ("wi-fi", "wifi"), ("wordlist", "word list"), ("back up", "backup"), ("backing up", "backup"),
                     ("next to", "beside"), ("side by side", "beside")):
        text = text.replace(two, one)
    return [w for w in re.findall(r"[a-z0-9]+", re.sub(r"n't\b|'\w\b", "", text)) if (len(w) > 1 or w.isdigit()) and w not in COMMON]


def words(text):
    return [stem(w) for w in split(text)]


@dataclass(frozen=True)
class Section:
    title: str
    body: str
    heads: frozenset  # the words of the title and the keywords, which count more
    counts: Counter
    length: int
    page: str = ""    # the page of the website's documentation, or nothing for a note


def pairs(found):
    """Neighbors, so that "lock the screen" is more than a "lock" and a "screen" somewhere."""
    return [f"{a} {b}" for a, b in zip(found, found[1:])]


def section(title, body, keywords="", above="", asked=None, page=""):
    heads = frozenset(words(f"{title} {keywords}"))
    lines = [words(line) for line in [above, title, *body.splitlines()]]
    counts = Counter(w for line in lines for w in line + pairs(line))
    title = f"{above}, {title}" if above else title
    counts.update(set(words((asked or {}).get(title, ""))))
    return Section(title, body, heads, counts, sum(map(len, lines)), page)


def pieces(text):
    """Cut a long section between lines, so that a small model gets the part that matters."""
    part = ""
    for line in text.splitlines():
        if len(part) + len(line) > PIECE and part.count("```") % 2 == 0:
            yield part
            part = ""
        part += line + "\n"
    if part.strip():
        yield part


@functools.cache
def sections(folder=FOLDER, handbook=None):
    """The notes, each as a whole, and the parts of the handbook."""
    found = []
    for path in sorted(folder.glob("*.md")):
        title, _, body = path.read_text(errors="replace").partition("\n")
        first, _, rest = body.partition("\n")
        keywords, body = (first[9:], rest) if first.startswith("Keywords:") else ("", body)
        if body.strip():
            found.append(section(title.lstrip("# "), body.strip(), keywords))
    for path in sorted((folder.parent / "answers").glob("*.md")):  # short answers to what people ask most
        for block in re.split(r"^(?=## )", path.read_text(errors="replace"), flags=re.M)[1:]:
            title, _, body = block.partition("\n")
            keywords, _, body = body.partition("\n") if body.startswith("Keywords:") else ("", "", body)
            found.append(section(title.lstrip("# "), body.strip(), keywords.removeprefix("Keywords:")))
    handbook = handbook or folder.parent / "handbook"
    try:  # what people say for it: {title: words}
        asked = json.loads((handbook / "words.json").read_text())
    except (OSError, ValueError):
        asked = {}
    for path in sorted(handbook.glob("*.md")):
        above = ""
        for block in re.split(r"^(?=##+ )", path.read_text(errors="replace"), flags=re.M)[1:]:
            head, _, body = block.partition("\n")
            title = head.lstrip("# ")
            if head.startswith("## "):
                above = title
            found += [section(title, part.strip(), above="" if title == above else above, asked=asked, page=path.stem) for part in pieces(body)]
    return found


def rarity(every):
    """In how many parts each word is, and a function for what a word weighs: a rare one says more."""
    known = Counter(w for s in every for w in s.heads | s.counts.keys())
    return known, lambda w: math.log(1 + (len(every) - known[w] + 0.5) / (known[w] + 0.5))


def rank(question, folder=FOLDER, before=""):
    """The parts of the notes and the handbook with a word of the question, the best first, as (score, section), and
    what each word weighs. before is the question before it, which counts if this one points back with a word such as
    "it". This is the usual BM25 ranking, with the words of a title counted extra."""
    every = sections(folder)
    known, rare = rarity(every)
    single = [w for w in known if " " not in w]
    wanted = {}
    for text, share in ((question, 1.0), (before if THIS.search(question) else "", 0.3)):
        asked = split(text)
        if len(asked) > 200:  # a pasted log: the question itself is before or after it
            asked = asked[:100] + asked[-100:]
        for word in asked:
            root = stem(word)
            others = words(MEANS.get(word) or MEANS.get(root, ""))
            if root not in known and not others and len(word) > 4 and len(asked) < 40:  # a typing mistake?
                root = next(iter(difflib.get_close_matches(root, single, 1, 0.82)), root)
            wanted[root] = max(wanted.get(root, 0), share)
            for other in others:
                wanted[other] = max(wanted.get(other, 0), share * 0.6)
        for pair in pairs([stem(w) for w in asked]):
            wanted[pair] = max(wanted.get(pair, 0), share * 0.6)
    average = sum(s.length for s in every) / max(len(every), 1)
    weight = {w: share * rare(w) for w, share in wanted.items() if known[w]}
    ranked = []
    for s in every:
        score = 0
        for w, worth in weight.items():
            n = s.counts[w] + 2 * (w in s.heads)
            if n:
                score += worth * n * 2.2 / (n + 1.2 * (0.6 + 0.4 * s.length / average))
        if score:
            ranked.append((score, s))
    return sorted(ranked, key=lambda r: -r[0]), weight


def fitting(body, weight):
    """A part without the points of its lists that have little to do with the question. A small model misses the one
    that matters among many, and reading them takes seconds."""
    if len(body) < WHOLE:
        return body
    lines = body.splitlines()
    worth = {}
    for i, line in enumerate(lines):
        if line.startswith("- "):
            found = words(line)
            worth[i] = sum(weight.get(w, 0) for w in {*found, *pairs(found)})
    best = max(worth.values(), default=0)
    if len(worth) < 4 or not best:
        return body
    return "\n".join(line for i, line in enumerate(lines) if worth.get(i, best) >= best * KEEP)


def lookup(question, folder=FOLDER, before="", room=ROOM):
    """Return the text of the parts that match a question best. The best one comes last, right before the question."""
    (ranked, weight), chosen = rank(question, folder, before), []
    for score, s in ranked:
        if score < max(LEAST, ranked[0][0] * NEAR) or len(chosen) == 6:
            break
        body = fitting(s.body, weight)
        if len(body) > room and chosen:  # a shorter part further down would fit, but not the question
            break
        chosen.append(f"{s.title}:\n{body}")
        room -= len(body)
    return "\n\n".join(reversed(chosen))


def named(s):
    """Where a part comes from, for the user."""
    title = s.title if ":" in s.title else s.title.replace(", ", ": ", 1)
    return f'"{title}", {SITE}{s.page}/' if s.page else f'"{title}"'


def exact(question, folder=FOLDER):
    """The part with exactly the name that was typed, or None."""
    plain = lambda text: re.sub(r"\W+", " ", text.lower()).strip()
    return next((s for s in sections(folder) if plain(s.title) == plain(question)), None)


@functools.cache
def renamed():
    """(a pattern for the names that Valcon's apps had before, {old name: today's}, {plain word: today's name})."""
    apps = [app for app in config.app_names().values() if isinstance(app, dict)]
    now = {old.lower(): app["name"] for app in apps for old in app.get("old", [])}
    plain = {key: app["name"].lower() for app in apps
             for key in ([app["word"].lower()] if app.get("word") else []) + [old.lower().removeprefix("valcon ") for old in app.get("old", [])]}
    pattern = re.compile(r"(?<![\w-])(" + "|".join(re.escape(old) for old in sorted(now, key=len, reverse=True)) + r")(?![\w-])", re.I) if now else None
    return pattern, now, plain


def todays_names(question):
    """The question with today's name for an app's old one, which people keep saying for a long time."""
    pattern, now, _plain = renamed()
    return pattern.sub(lambda found: now[found[1].lower()], question) if pattern else question


def plain_words():
    return renamed()[2]


def find(question, folder=FOLDER, before=""):
    """What the documentation has for a question: (the part with exactly that name or None, the nearest four, whether
    these are worth a look). Any other part needs the model's yes first: word by word, "Do my settings stay when I
    remove an app?" looks like an answer to "Does installing again delete my home folder?"."""
    question = todays_names(question)
    every = sections(folder)
    if same := exact(question, folder):
        return same, [same], True
    if name := WHAT_IS.fullmatch(question):  # "What is Nazron?": the part with that name above it
        name, asked = name[1].lower(), question.strip(" ?!.").lower()
        for s in every:
            if s.title.lower().rstrip("?") == asked or s.title.split(":")[0].lower().removeprefix("valcon ") in (name, plain_words().get(name)):
                return s, [s], True
    ranked, _weight = rank(question, folder, before)
    asked, nearest = set(words(question)), [s for _score, s in ranked[:4]]
    if not asked or not ranked or len(question.split()) < 2:
        return None, nearest, False
    _known, rare = rarity(every)
    also = {w: set(words(MEANS.get(w, ""))) for w in split(question)}
    also = {stem(w): others or set(words(MEANS.get(stem(w), ""))) for w, others in also.items()}
    total = lambda found: sum(map(rare, found))
    score, best = ranked[0]
    has = total(w for w in asked if {w, *also.get(w, ())} & (best.heads | best.counts.keys())) / total(asked)
    return None, nearest, has >= HAS or score >= STORY  # a story around it has many other words


def fitted(s, question, folder=FOLDER, before=""):
    return fitting(s.body, rank(question, folder, before)[1])


def shown(s, question, folder=FOLDER, before=""):
    """A part word for word, with its source."""
    return f"From Valcon's documentation, {named(s)}:\n\n{fitted(s, question, folder, before)}"


def known(name, folder=FOLDER):
    """Whether the documentation has every word of a name, such as "rockyou"."""
    asked = words(name.replace("_", " "))
    return bool(asked) and all(any(w in s.counts for s in sections(folder)) for w in asked)


def titled(question, folder=FOLDER):
    """Whether one part is about exactly what a question names, such as "client mode"."""
    asked = set(words(question))
    return any(asked <= set(words(s.title)) for s in sections(folder)) if asked else False


def unsure(parts, once=False):
    """Where to look when no part surely answers a question. once: the user can't answer with a number."""
    pages = "".join(f"{i}. {named(s)}\n" for i, s in enumerate(parts, 1))
    return ("I don't know: nothing in Valcon's documentation surely answers this, and I would only be guessing.\n\n"
            + ("" if not pages else f"One of these parts may help. {'To read it, ask with exactly its name' if once else 'Type its number to read it'}:\n\n{pages}\n")
            + f"You can also search in Settings (Meta+Shift+X), or read {SITE}.")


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


def unknown(answer, folder=FOLDER, seen=""):
    """What an answer names that is not there: Valcon's commands and shortcuts, and Debian's packages. A small model makes
    up names that look right. seen is the conversation so far, whose names are not the model's own."""
    text = "\n".join(f"{s.title}\n{s.body}" for s in sections(folder)) + "\n" + seen
    said, commands = [], set(COMMAND.findall(text))
    for name in dict.fromkeys(COMMAND.findall(answer)):
        if name not in commands and not shutil.which(name, path=sandbox.PATH):
            said.append(f"there is no command {name}")
    # A word after a command that the documentation has many words for, such as "valcon-ai encrypt-disk"
    code = re.findall(r"`+([^`]+)`+", answer) + re.findall(r"^\s*(?:[-*] |\d+\. |\$ )?(sudo apt(?:-get)? [a-z0-9.+ -]+?)\.?\s*$", answer, re.M)
    options = {}
    for name, word in WORD.findall(text):
        options.setdefault(name, set()).add(word)
    for name, word in dict.fromkeys(found for c in code for found in WORD.findall(c)):
        if len(options.get(name, ())) >= 5 and word not in options[name] and not re.search(rf"\b{word}\b", seen):
            said.append(f"Valcon's documentation has no {name} {word}")
    listed = {keys(k) for k in SHORTCUT.findall(text)}
    for shortcut in dict.fromkeys(SHORTCUT.findall(answer)) if sections(folder) else []:
        if keys(shortcut) not in listed:
            said.append(f"{shortcut} is not in Valcon's list of shortcuts (Meta+/ shows it)")
    # Only in a command are the words after "install" sure to be packages. A sentence may go on after them.
    wanted = [n for c in code for names in INSTALL.findall(c) for n in re.sub(r"(?:^| )-t +\S+", "", names).split() if n not in COMMON]
    return said + [f"Debian has no package {n}" for n in missing([n for n in dict.fromkeys(wanted) if PACKAGE.fullmatch(n)][:8])]


def keys(shortcut):
    """A shortcut's keys, whichever way it was written."""
    return frozenset({"super": "meta", "win": "meta", "windows": "meta"}.get(k, k) for k in re.split(r"\s*\+\s*", shortcut.lower()))


def missing(names):
    """Which of these packages apt does not know. None if this computer has no list of packages yet."""
    if not names or not shutil.which("apt-cache"):
        return []
    try:
        p = subprocess.run(["apt-cache", "policy", *names, "coreutils"], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=10, env={"PATH": sandbox.PATH, "LC_ALL": "C.UTF-8"})
    except (OSError, subprocess.TimeoutExpired):
        return []
    found = dict(re.findall(r"^(\S+):\n(?:  .*\n)*?  Candidate: (\S+)", p.stdout, re.M))
    if "http" not in p.stdout:  # the lists were never downloaded, so apt only knows what is installed
        return []
    return [n for n in names if found.get(n, "(none)") == "(none)" and not provided(n)]


def provided(name):
    """Whether another package brings this one, as bind9-dnsutils does for dnsutils. apt installs that one then."""
    try:
        p = subprocess.run(["apt-cache", "showpkg", name], stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=10,
                           env={"PATH": sandbox.PATH, "LC_ALL": "C.UTF-8"})
    except (OSError, subprocess.TimeoutExpired):
        return True
    return bool(p.stdout.partition("Reverse Provides:")[2].strip())


def tool_list():
    """The tools on this system, from the same table that decides what may run."""
    run = [f"- {n}: {t.purpose} Options: {t.usage()}" for n, t in tools.TOOLS.items() if tools.installed(n)]
    hand = [f"- {n}: {p}" for n, p in tools.MANUAL.items() if tools.installed(n)]
    text = "You can suggest these with run_tool:\n" + "\n".join(run) if run else \
        "None of the scanning tools are installed on this system."
    return text + ("\nThe tester runs these by hand:\n" + "\n".join(hand) if hand else "")
