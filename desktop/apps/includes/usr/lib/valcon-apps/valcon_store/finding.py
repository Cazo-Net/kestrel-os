"""What someone means by the words in the search field, and which app comes first.

People type "obs", "discrod", "photo shop", "app to edit photos", "nmap" or "netflix". The catalog only knows apps by the
words that their makers wrote. So this knows the kinds of apps, programs from other systems, web sites and games that people
ask for (picks.json), looks at what Valcon has already, puts well-known apps before unknown ones, and forgives spelling.
"""
import difflib
import json
import math
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from . import catalog

PROGRAMS = Path("/usr/share/applications")
GAMES = Path("/usr/share/valcon-gaming/anticheat-games.json")  # belongs to Valcon Gaming; its "fields" say what stands where
# Words that say nothing about which app is meant.
FILLER = set("""a an the app apps application applications program programs software tool tools for to of and with in on my me i want need get install download
    free best good great new latest easy simple open source please that can which how do use using like linux windows mac pc computer desktop version""".split())
CLOSE = .77  # how alike two spellings must be: "discrod" and "Discord" are, "signal" and "sigma" are not


@dataclass
class Found:
    apps: list = field(default_factory=list)  # rows of the catalog, and entries of the menu in the same form
    note: str = ""
    site: str = ""  # a web site that does the same
    sure: int = 0  # how many of the first apps are surely meant
    package: str = ""  # Debian's package to look for as well: many tools for the terminal are in no list of apps


def flat(text):
    """Only letters, digits and +, without accents, because "OBS Studio", "obs-studio" and "OBSStudio" are the same."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"[^\w+]|_", "", text.casefold())


def stem(word):
    """A word without its ending: "editor", "editing" and "edit" are the same, and so are "photo" and "photos"."""
    return re.sub(r"(?<=\w{3})(ings?|ers?|ors?|es|e|s)$", "", word)


def stems(text):
    return frozenset(stem(w) for w in re.findall(r"[\w+]+", text.lower()) if w not in FILLER)


def menu(folder=PROGRAMS):
    """Valcon's own programs and the tools that come with it, from their entries in the menu."""
    found = []
    for path in sorted(folder.glob("valcon-*.desktop")):
        facts = {}
        try:
            for line in path.read_text(errors="replace").splitlines():
                if line.startswith("[") and line != "[Desktop Entry]":
                    break
                name, _, value = line.partition("=")
                facts.setdefault(name.strip(), value.strip())
        except OSError:
            continue
        if facts.get("NoDisplay") != "true" and path.stem != "valcon-store" and facts.get("Name"):
            icon = facts.get("Icon", "")
            found.append({"key": path.stem, "name": facts["Name"], "summary": facts.get("Comment", ""), "words": facts.get("Keywords", "").lower(),
                          "kind_of": facts.get("GenericName", ""), "icon": icon, "launch": path.name})
    return found


class Finder:
    """Searches one catalog. popular: the ratings, which also say how many people gave some."""

    def __init__(self, known, picks, popular=(), whole=True):
        self.catalog, self.picks, self.popular = known, picks, dict(popular)
        self.whole = whole  # False as long as Flathub's list is missing: then a guess would be wrong
        self.also = {o["key"]: o["names"] for o in picks["own"]}
        self.here = []
        self.shown = {k for s in picks["discover"] for k in s["keys"]} | {f["key"] for f in picks["featured"]} | {
            k for t in ("Create", "Develop", "Work") for k in picks[t]["keys"]}
        self.names = {}
        for part in ("instead", "aka", "sites", "kinds"):  # a later one wins: "media player" is a kind before it is Media Player Classic
            for entry in picks[part]:
                self.names.update((flat(n), (part, entry)) for n in entry["names"])
        self.kinds = {s: e for e in picks["kinds"] for n in e["names"] if (s := stems(n))}
        self.games = None
        self.spellings = None

    def find(self, text, here=()):
        """here: Valcon's own programs, as menu() gives them."""
        self.here = [{**o, "also": self.also.get(o["key"], [])} for o in here]
        text = " ".join(text.split())[:100]
        found = self.look(text) if flat(text) else Found()
        if re.fullmatch(r"[a-z0-9][a-z0-9+. -]+", text.lower()) and not found.site and not found.package:
            found.package = text.lower().replace(" ", "-")
        return found

    def look(self, text, guess=True):
        name = flat(text)
        part, entry = self.names.get(name, ("", None))
        if not entry and (kind := self.kinds.get(stems(text))):
            part, entry = "kinds", kind
        ours, near = self.ours(text)
        found = self.ranked(text)
        if not entry and not any(flat(a["name"]).startswith(name) for a in found):  # "Visual Studio Code" isn't "Visual Studio"
            entry = catalog.instead_of(text, self.picks["instead"])
            part = "instead" if entry else ""
        note = site = ""
        first = self.catalog.by_keys(entry.get("use", ())) if entry else []
        if part == "instead":
            note = instead(entry, first)
        elif part in ("aka", "sites"):
            note = entry.get("why", "")
        if entry:
            site = entry.get("site", "")
            if "own" in entry:
                ours = [o for o in self.here if o["key"] == entry["own"]] + [o for o in ours if o["key"] != entry["own"]]
        if not entry and not ours and not any(flat(a["name"]) == name for a in found) and (game := self.game(name)):
            note, first = game
            ours = [o for o in self.here if o["key"] == "valcon-gaming"]
        begins = lambda a: flat(a["name"]).startswith(name) or any(w.startswith(name) for w in re.findall(r"\w+", a["name"].lower()))
        apps, seen = [], set()
        same = [a for a in found if flat(a["name"]) == name]
        for a in [*(o for o in ours if flat(o["name"]) == name), *([] if part else same), *(ours if not part or "own" in entry else []), *first, *ours,
                  *filter(begins, found), *near, *found]:
            if a["key"] not in seen:
                seen.add(a["key"])
                apps.append(a)
        if not apps and not note and guess and self.whole:
            return self.guess(text)
        sure = len({a["key"] for a in [*first, *same, *(o for o in ours if flat(o["name"]) == name or entry and o["key"] == entry.get("own"))]})
        return Found(apps[:60], note, site, sure, entry.get("package", "") if entry else "")

    # What the image brings along.

    def ours(self, text):
        """Valcon's programs with this name, and those that do this."""
        name, word = flat(text), text.lower()
        if len(name) < 3:
            return [], []
        named = [o for o in self.here if flat(o["name"].removeprefix("Valcon ").removeprefix("Get ")).startswith(name) or flat(o["name"]).startswith(name)
                 or any(flat(n).startswith(name) for n in o["also"])]
        named.sort(key=lambda o: name not in map(flat, (o["name"], o["name"].removeprefix("Valcon "), *o["also"])))
        does = [o for o in self.here if o not in named and (word in o["words"].split(";") or word == o["kind_of"].lower())]
        does.sort(key=lambda o: o["key"] == "valcon-settings")  # it knows a word for everything
        return named[:6], does[:2]

    # The catalog.

    def ranked(self, text):
        """The catalog's apps for these words, best first: by the name, by how well known the app is, and last by the text."""
        words = re.findall(r"\w+", text.lower())
        if not words:
            return []
        query = " ".join(f'"{w}"*' if len(w) > 1 or len(text) == 1 else f'"{w}"' for w in words)
        rows = self.catalog.rows("SELECT app.id, app.key, app.name, app.kind, app.keywords, bm25(words, 10, 4, 2) AS fits FROM words JOIN app ON app.id = words.rowid "
                                 "WHERE words MATCH ?", query)
        name = flat(text)

        def worth(a):
            own, parts = flat(a["name"]), re.findall(r"\w+", a["name"].lower())
            named = sum(3 * (w in parts) or any(p.startswith(w) for p in parts) for w in words) / len(words)
            keys = re.findall(r"\w+", a["keywords"].lower())
            whole = all(w in parts or w in keys for w in words)
            points = 8 * (own == name) + 4 * own.startswith(name) + named + whole
            points += self.known(a["key"]) * (1 if whole or named else .4) - (a["kind"] == "console-application")
            return -points, a["fits"], a["name"].lower()
        return self.rows_of([a["id"] for a in sorted(rows, key=worth)[:60]])

    def known(self, key):
        """How well known an app is, from 0 to about 6."""
        return 1.2 * math.log10(1 + (self.popular.get(key) or (0, 0))[1]) + 1.5 * (key in self.shown)

    def rows_of(self, numbers):
        rows = {a["id"]: a for a in self.catalog.rows(f"SELECT * FROM app WHERE id IN ({','.join('?' * len(numbers))})", *numbers)}
        return [rows[n] for n in numbers]

    # When nothing has these words.

    def guess(self, text):
        """The likeliest meaning of words that nothing has: written together or apart, among other words, or misspelled."""
        name = flat(text)
        if len(name) > 3 and (joined := [a for a in self.all() if name in flat(a["name"])]):
            joined.sort(key=lambda a: (not flat(a["name"]).startswith(name), -self.known(a["key"])))
            return Found(self.rows_of([a["id"] for a in joined[:60]]))
        words = re.findall(r"[\w+]+", text.lower())
        if (fewer := [w for w in words if w not in FILLER]) and len(fewer) < len(words) and (found := self.look(" ".join(fewer), False)).apps:
            return found
        if near := self.close(name):
            found = self.look(near, False)
            if found.apps or found.note:
                return Found(found.apps, f"Nothing is called “{text}”. This is for “{near}”.{' ' + found.note if found.note else ''}", found.site)
        return Found()

    def all(self):
        return self.catalog.rows("SELECT id, key, name FROM app")

    def close(self, name):
        """The best known name that is spelled almost like this one."""
        if len(name) < 4:
            return ""
        if self.spellings is None:
            self.spellings = {flat(o["name"]): (o["name"], 1) for o in self.here}
            for a in self.all():
                own = flat(a["name"])
                if self.known(a["key"]) >= self.spellings.get(own, ("", -1))[1]:
                    self.spellings[own] = a["name"], self.known(a["key"])
            for part in ("aka", "instead", "sites"):
                self.spellings.update((flat(n), (e.get("title") if len(e["names"]) == 1 and "title" in e else n.title() if n.islower() else n, 3))
                                      for e in self.picks[part] for n in e["names"] if len(n) > 3)
        near = difflib.get_close_matches(name, self.spellings, 8, CLOSE)
        likely = max(near, key=lambda n: difflib.SequenceMatcher(None, name, n).ratio() + .04 * self.spellings[n][1], default="")
        return self.spellings[likely][0] if likely else ""

    # Games that no list of apps has, because their own shops sell them.

    def game(self, name):
        """What to say about this game, and the shops for it."""
        name = flat(self.picks["games"]["short"].get(name, name))
        if self.games is None:
            self.games = {flat(n): (n, "", "steam") for n in self.picks["games"]["steam"]}
            try:
                told = json.loads(GAMES.read_text(encoding="utf-8"))
                at = {n: told["fields"].index(n) for n in ("name", "status", "number in Steam")}
                for g in told["games"]:
                    entry = g[at["name"]], g[at["status"]], "steam" if g[at["number in Steam"]] or flat(g[at["name"]]) in self.games else ""
                    self.games[flat(g[at["name"]])] = entry
                    self.games.setdefault(flat(re.sub(r"\s*\([^)]*\)\s*$", "", g[at["name"]])), entry)
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                pass  # Valcon Gaming isn't here, or has another list by now
        if name not in self.games:
            return None
        title, status, shop = self.games[name]
        title = " ".join(re.sub("[™®©]", "", title).split())[:60]
        if status in ("refuses", "fails"):
            return f"{title} doesn't run on Linux online, because of its protection against cheating. If it has a part that you play alone, that may still work.", []
        if status == "locked":
            return f"{title} needs a special start of the computer. Valcon Gaming sets it up.", []
        shops = self.catalog.by_keys(["com.valvesoftware.steam"] if shop else ["com.heroicgameslauncher.hgl", "net.lutris.lutris"])
        return f"{title} is a game. You get it in {'Steam' if shop else 'its own shop, which one of these opens'}.", shops


def instead(entry, apps):
    """What to say about an app that the store doesn't have."""
    lead = {0: "", 1: " This is the closest."}.get(len(apps), " These are the closest.")
    return entry.get("why") or f"{entry['title']} isn't {'in the store' if entry.get('absent') else 'made for Linux'}.{lead}"
