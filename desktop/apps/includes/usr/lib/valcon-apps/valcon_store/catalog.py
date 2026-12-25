"""The list of apps, kept in a small SQLite file so that the store opens and searches at once.

It is made from what Debian and Flathub publish about their apps (AppStream). apt and flatpak
download those files and check their signatures; this module only reads them. Debian's part
comes with the image, because a stable release hardly changes: so "apt update" stays small.
"""
import fcntl
import gzip
import itertools
import json
import lzma
import os
import re
import sqlite3
import xml.etree.ElementTree as ET
from pathlib import Path

VERSION = 2
HERE = Path(__file__).parent
SHIPPED = Path("/usr/share/valcon-store/catalog.db")  # made with the image, so the store is never empty
CACHE = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "valcon-store"
FLATPAK = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "flatpak"
DEBIAN_ICONS = "/usr/share/valcon-store/icons"
KINDS = {"desktop-application", "desktop", "console-application", "web-application"}
SCHEMA = """
CREATE TABLE info (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE app (id INTEGER PRIMARY KEY, name TEXT, summary TEXT, about TEXT, categories TEXT, icon TEXT,
                  key TEXT UNIQUE, keywords TEXT, launch TEXT, kind TEXT, shots TEXT);
CREATE TABLE offer (app INTEGER, source TEXT, ref TEXT, maker TEXT, license TEXT, free INTEGER,
                    verified INTEGER, homepage TEXT, version TEXT, PRIMARY KEY (app, source, ref)) WITHOUT ROWID;
CREATE INDEX offer_ref ON offer (source, ref);
CREATE VIRTUAL TABLE words USING fts5 (name, keywords, summary, content='', tokenize='unicode61 remove_diacritics 2', prefix='2 3');
"""
# Debian lists some apps under a package that only has their pictures and menu entry. These have the program.
PROGRAM_IN = {"angband-data": "angband", "calc-common": "calc", "codeblocks-common": "codeblocks", "debian-reference-common": "debian-reference",
              "doublecmd-common": "doublecmd-qt", "emacs-common": "emacs", "fcitx-data": "fcitx", "fotoxx-common": "fotoxx", "gretl-common": "gretl",
              "megaglest-data": "megaglest", "planner-data": "planner", "vim-common": "vim", "vim-gui-common": "vim-gtk3", "xbubble-data": "xbubble"}
USELESS = {"alsaplayer-common", "gnome-shell-extension-gsconnect", "gnome-shell-extension-manager", "gnome-shell-extension-prefs"}  # no window at all, or only in GNOME
# The headings in the store, and the AppStream categories under each.
GROUPS = {
    "Internet": {"Network", "WebBrowser", "Email", "Chat", "InstantMessaging"},
    "Office": {"Office"},
    "Pictures": {"Graphics", "Photography"},
    "Music and video": {"AudioVideo", "Audio", "Video"},
    "Development": {"Development", "IDE"},
    "Security": {"Security"},
    "Games": {"Game"},
    "Learning": {"Education", "Science"},
    "Tools": {"Utility", "System", "Settings"},
}


def same(component):
    """The part of an app's ID that Debian and Flathub share."""
    return re.sub(r"\.desktop$", "", component.strip()).lower()


def is_free(license_):
    """True or False when the entry says so, None when it does not."""
    if not license_:
        return None
    return "proprietary" not in license_.lower()


def text_of(markup):
    """Turn a description's paragraphs and lists into plain text."""
    if not markup:
        return ""
    try:
        root = ET.fromstring(f"<d>{markup}</d>") if isinstance(markup, str) else markup
    except ET.ParseError:
        return " ".join(re.sub(r"<[^>]*>", " ", markup).split())
    parts = []
    for e in root:
        if e.tag in ("ul", "ol"):
            parts.append("\n".join("• " + " ".join("".join(i.itertext()).split()) for i in e if i.tag == "li"))
        else:
            parts.append(" ".join("".join(e.itertext()).split()))
    return "\n\n".join(p for p in parts if p)


def shots_of(pictures):
    """The pictures of an app in use, as [address, width, height], each about as wide as the store shows it."""
    found = []
    for sizes in pictures:
        fit = [s for s in sizes if s[0].startswith("https://") and 300 <= s[1] <= 1400 and s[2] > 0]
        if fit:
            found.append(max(fit, key=lambda s: s[1]))
    return json.dumps(found[:6]) if found else ""


def _open(path):
    path = str(path)
    return lzma.open(path, "rb") if path.endswith(".xz") else gzip.open(path, "rb") if path.endswith(".gz") else open(path, "rb")


def debian(paths, icons=DEBIAN_ICONS, pictures=None):
    """Yield the apps in Debian's own lists. Used while the image is built.

    pictures is a newer list that is not signed: only the addresses of pictures are taken from it.
    """
    if pictures is not None:
        fresh = {e["key"]: e["shots"] for e in debian([pictures])} if Path(pictures).exists() else {}
        for e in debian(paths, icons):
            yield {**e, "shots": fresh.get(e["key"], "")}
        return
    import yaml
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    for path in sorted(paths):
        with _open(path) as f:
            for d in yaml.load_all(f, loader):
                if not isinstance(d, dict):
                    continue
                if d.get("Type") not in KINDS or not d.get("Package"):
                    continue
                icon = ""
                cached = (d.get("Icon") or {}).get("cached") or []
                if cached:
                    best = max((i for i in cached if not i.get("scale")), key=lambda i: i.get("width", 0), default=cached[0])
                    icon = f"{icons}/{best['name']}"
                first = lambda key: (d.get(key) or {}).get("C") or ""
                media = "https://appstream.debian.org/media/trixie/"
                shots = [[[media + i["url"], i.get("width", 0), i.get("height", 0)] for i in s.get("thumbnails") or [] if i.get("url")]
                         for s in d.get("Screenshots") or [] if isinstance(s, dict)]
                yield {"key": same(d["ID"]), "shots": shots_of(shots), "source": "debian", "ref": d["Package"], "name": first("Name"),
                       "summary": first("Summary"), "about": text_of(first("Description")),
                       "keywords": " ".join(map(str, first("Keywords") or [])), "categories": d.get("Categories") or [],
                       "icon": icon, "maker": ((d.get("Developer") or {}).get("name") or {}).get("C") or d.get("ProjectGroup") or "",
                       "license": d.get("ProjectLicense") or "", "free": True, "verified": None,
                       "homepage": (d.get("Url") or {}).get("homepage") or "", "version": "", "kind": d["Type"],
                       "launch": (((d.get("Launchable") or {}).get("desktop-id") or [d["ID"] if d["ID"].endswith(".desktop") else ""])[0])}


def flathub(path=None):
    """Yield the apps in Flathub's list, which flatpak keeps in the user's home."""
    base = FLATPAK / "appstream/flathub/x86_64/active"
    path = Path(path) if path else base / "appstream.xml.gz"
    if not path.exists():
        return
    lang = "{http://www.w3.org/XML/1998/namespace}lang"
    with _open(path) as f:
        for _, c in ET.iterparse(f):
            if c.tag != "component":
                continue
            bundle = c.find("bundle[@type='flatpak']")
            if c.get("type") in KINDS and bundle is not None and (bundle.text or "").startswith("app/"):
                first = lambda tag: next((e for e in c.findall(tag) if not e.get(lang)), None)
                word = lambda tag: " ".join("".join(e.itertext()).split()) if (e := first(tag)) is not None else ""
                custom = {v.get("key"): v.text for tag in ("custom", "metadata") for v in c.findall(f"{tag}/value")}
                icon = max((i for i in c.findall("icon[@type='cached']")), key=lambda i: int(i.get("width") or 0), default=None)
                license_ = word("project_license")
                release = c.find("releases/release")
                shots = [[[i.text or "", int(i.get("width") or 0), int(i.get("height") or 0)] for i in s.findall("image")
                          if i.get("type") == "thumbnail" and not i.get(lang)] for s in c.findall("screenshots/screenshot")]
                yield {"key": same(word("id")), "shots": shots_of(shots), "source": "flathub", "ref": bundle.text, "name": word("name"),
                       "summary": word("summary"), "about": text_of(first("description")),
                       "keywords": " ".join(k.text or "" for k in c.findall("keywords/keyword") if not k.get(lang)),
                       "categories": [e.text for e in c.findall("categories/category") if e.text],
                       "icon": f"{path.parent}/icons/{icon.get('width', 64)}x{icon.get('height', 64)}/{icon.text}" if icon is not None else "",
                       "maker": word("developer/name") or word("developer_name"), "license": license_, "free": is_free(license_),
                       "verified": custom.get("flathub::verification::verified") == "true", "homepage": next((u.text or "" for u in c.findall("url") if u.get("type") == "homepage"), ""),
                       "version": release.get("version", "") if release is not None else "", "kind": c.get("type"), "launch": ""}
            c.clear()


def stamp(paths):
    """What a catalog was made from, to see when it is out of date."""
    found = []
    for p in sorted(map(str, paths)):
        try:
            s = os.stat(p)
            found.append([p, s.st_size, int(s.st_mtime)])
        except OSError:
            pass
    return json.dumps(found)


def sources():
    return [SHIPPED, FLATPAK / "appstream/flathub/x86_64/active/appstream.xml.gz"]


def build(target, entries, made_from=""):
    """Write a new catalog and put it in place in one step. Return the number of apps."""
    target = Path(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    new = target.with_name(f"{target.name}.{os.getpid()}")
    new.unlink(missing_ok=True)
    db = sqlite3.connect(new)
    try:
        db.executescript("PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF;" + SCHEMA)
        apps = {}
        for e in entries:
            if not e["name"] or not re.fullmatch(r"[\w.+/-]+", e["ref"]) or e["source"] == "debian" and e["ref"] in USELESS:
                continue
            if e["source"] == "debian":
                e = {**e, "ref": PROGRAM_IN.get(e["ref"], e["ref"])}
            known = apps.setdefault(e["key"], {**e, "offers": {}})
            for field in ("summary", "about", "icon", "keywords", "launch"):  # fill what the first source left out
                known[field] = known[field] or e[field]
            if e["source"] == "flathub" or not known["shots"]:  # Flathub's pictures show a newer version
                known["shots"] = e["shots"] or known["shots"]
            known["offers"][e["source"], e["ref"]] = e
        for number, (key, a) in enumerate(apps.items(), 1):
            db.execute("INSERT INTO app VALUES (?,?,?,?,?,?,?,?,?,?,?)", (number, a["name"], a["summary"], a["about"], " ".join(a["categories"]), a["icon"],
                                                                             key, a["keywords"], a["launch"], a["kind"], a["shots"]))
            db.execute("INSERT INTO words (rowid, name, keywords, summary) VALUES (?,?,?,?)", (number, a["name"], a["keywords"], a["summary"]))
            for o in a["offers"].values():
                db.execute("INSERT OR IGNORE INTO offer VALUES (?,?,?,?,?,?,?,?,?)", (number, o["source"], o["ref"], o["maker"], o["license"],
                                                                                     o["free"], o["verified"], o["homepage"], o["version"]))
        db.executemany("INSERT INTO info VALUES (?,?)", (("version", str(VERSION)), ("made_from", made_from)))
        db.execute("INSERT INTO words (words) VALUES ('optimize')")
        db.commit()
        db.close()
        os.replace(new, target)
        return len(apps)
    finally:
        db.close()
        new.unlink(missing_ok=True)


def refresh():
    """Rebuild the user's catalog when the image or flatpak has a newer list. Return True if it changed."""
    now = stamp(sources())
    CACHE.mkdir(parents=True, exist_ok=True)
    with open(CACHE / "lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        path = CACHE / "catalog.db"
        if Catalog.info(path).get("made_from") == now:
            return False
        build(path, itertools.chain(shipped(), flathub()), now)
        return True


def shipped():
    """The apps in the image's catalog, which are Debian's."""
    if not Catalog.info(SHIPPED):
        return
    db = sqlite3.connect(f"file:{SHIPPED}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        for row in db.execute("SELECT * FROM app JOIN offer ON app = id ORDER BY id"):
            yield {**dict(row), "categories": row["categories"].split()}
    finally:
        db.close()


class Catalog:
    def __init__(self, path=None):
        mine = CACHE / "catalog.db"
        self.path = Path(path) if path else mine if self.info(mine) else SHIPPED
        self.db = None
        if self.info(self.path):
            self.db = sqlite3.connect(f"file:{self.path}?mode=ro", uri=True)
            self.db.row_factory = sqlite3.Row

    @staticmethod
    def info(path):
        """The catalog's facts, or nothing if it is missing, damaged or from another version."""
        try:
            db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
            try:
                facts = dict(db.execute("SELECT key, value FROM info"))
            finally:
                db.close()
            return facts if facts.get("version") == str(VERSION) else {}
        except sqlite3.Error:
            return {}

    def rows(self, sql, *values):
        return self.db.execute(sql, values).fetchall() if self.db else []

    def count(self):
        return self.rows("SELECT count(*) FROM app")[0][0] if self.db else 0

    def search(self, text, limit=60):
        words = re.findall(r"\w+", text)
        if not words:
            return []
        query = " ".join(f'"{w}"*' for w in words)
        return self.rows("""SELECT app.* FROM words JOIN app ON app.id = words.rowid WHERE words MATCH ?
                            ORDER BY lower(app.name) = lower(?) DESC, bm25(words, 10, 4, 2) LIMIT ?""", query, text.strip(), limit)

    def group(self, title, limit=None):
        wanted = GROUPS[title]
        found = [a for a in self.rows("SELECT * FROM app ORDER BY name COLLATE NOCASE") if wanted & set(a["categories"].split())]
        return found[:limit]

    def app(self, number):
        return next(iter(self.rows("SELECT * FROM app WHERE id = ?", number)), None)

    def offers(self, key):
        """Where an app comes from: Debian first, then Flathub."""
        return self.rows("SELECT offer.* FROM offer JOIN app ON app.id = app WHERE key = ? ORDER BY source, ref", key)

    def by_ref(self, source, ref):
        return next(iter(self.rows("SELECT app.* FROM app JOIN offer ON app = id WHERE source = ? AND ref = ?", source, ref)), None)

    def by_keys(self, keys):
        """The apps with these IDs, in this order, leaving out what no source has."""
        found = {a["key"]: a for a in self.rows(f"SELECT * FROM app WHERE key IN ({','.join('?' * len(keys))})", *keys)}
        return [found[k] for k in keys if k in found]


# Apps for mice and keyboards that find nothing without a part in the system, which only Debian's version brings.
WITH_SYSTEM = {"piper", "solaar"}


def best(offers, categories):
    """Which offer to use when the user doesn't choose. The first that fits:

    Security and system tools from Debian, because a sandbox keeps them from the hardware and files
    they work on. The same for a few apps that need a part in the system. Then what the maker publishes, which is newest and needs no password. Then Debian.
    """
    debian_ = next((o for o in offers if o["source"] == "debian"), None)
    if debian_ and (debian_["ref"] in WITH_SYSTEM or set(categories.split()) & {"Security", "System", "Monitor"}):
        return debian_
    return next((o for o in offers if o["verified"]), None) or debian_ or offers[0]


def picks():
    """The store's own suggestions: apps to start with, and what to use instead of apps that Linux lacks."""
    return json.loads((HERE / "picks.json").read_text())


def instead_of(text, known):
    """The entry for a program without a Linux version that this search is about, if any."""
    text = " ".join(re.findall(r"[\w+.]+", text.lower()))
    if len(text) < 4:
        return None
    return next((e for e in known if any(n == text or len(text) > 4 and n.startswith(text) or f" {n} " in f" {text} " for n in e["names"])), None)
