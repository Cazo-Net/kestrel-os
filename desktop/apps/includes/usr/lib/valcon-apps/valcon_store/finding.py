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
    free best good great new latest easy simple open source please that can which how do use using like linux windows mac pc computer laptop desktop version
    something some someone thing alternative alternatives replacement similar what instead who where
    programm programme kostenlos kostenlose fur und zum mit der die das programa programas aplicacion para de del el los las un una gratis
    logiciel logiciels pour le la les des du gratuit gratuits gratuite برنامج برامج تطبيق مجاني مجانا من
    herunterladen descargar telecharger تحميل تنزيل""".split())
ROMAN = "I II III IV V VI VII VIII IX X XI XII XIII XIV XV".split()
SAY = {"download", "windows", "open", "install", "herunterladen", "descargar", "telecharger", "تحميل", "تنزيل"}  # of these, the ones that do say something in "download videos" and "run windows programs"
CLOSE = .77  # how alike two spellings must be: "discrod" and "Discord" are, "signal" and "sigma" are not


@dataclass
class Found:
    apps: list = field(default_factory=list)  # rows of the catalog, and entries of the menu in the same form
    note: str = ""
    site: str = ""  # a web site that does the same
    sure: int = 0  # how many of the first apps are surely meant
    package: str = ""  # Debian's package to look for as well: many tools for the terminal are in no list of apps
    guessed: bool = False  # the words may be misspelled: a package with exactly this name is the better answer


def plain(text):
    """Small letters without accents. Arabic is written in several ways too, with and without its article."""
    text = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)).casefold()
    return re.sub(r"\bال(?=\w{3})", "", text.translate({ord("ة"): "ه", ord("ى"): "ي"}))


def flat(text):
    """Only letters, digits and +, without accents, because "OBS Studio", "obs-studio" and "OBSStudio" are the same."""
    return re.sub(r"[^\w+]|_", "", plain(text))


def stem(word):
    """A word without its ending: "editor", "editing" and "edit" are the same, and so are "photo" and "photos"."""
    return re.sub(r"(?<=\w{3})(ings?|ers?|ors?|es|e|s)$", "", word)


def stems(text, but=FILLER):
    return frozenset(stem(w) for w in re.findall(r"[\w+]+", plain(text)) if w not in but)


def titles(title):
    """The names that people use for a game: "Diablo 4" for "Diablo IV", "Sims 4" with and without "The", and "Sekiro" without what follows."""
    title = re.sub(r"\s*\([^)]*\)\s*$", "", re.sub("[™®©]", "", title))
    counted = re.sub(r"(?<= )(I{1,3}|IV|VI{0,3}|IX|XI{0,3}|XIV|XV)\b", lambda m: str(ROMAN.index(m[0]) + 1), title)
    whole = [n for t in (title, counted) for n in (t, re.sub("^The ", "", t))]
    return [flat(n) for n in whole], [flat(re.split(r":| - ", n)[0]) for n in whole] + [flat(re.sub(r" [\d.]+$", "", re.split(":", n)[0])) for n in whole]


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
        for part in ("instead", "aka", "tools", "sites", "kinds"):  # a later one wins: "media player" is a kind before it is Media Player Classic
            for entry in picks[part]:
                self.names.update((flat(n), (part, entry)) for n in entry["names"])
        # "Remove programs" is not the only kind of removing: a name of which little stays counts only with all its words.
        self.kinds = {s: e for e in picks["kinds"] for n in e["names"] for s in (stems(n), stems(n, FILLER - SAY)) if len(s) > 1 or s and " " not in n}
        self.games = None
        self.spellings = None

    def find(self, text, here=()):
        """here: Valcon's own programs, as menu() gives them."""
        self.here = [{**o, "also": self.also.get(o["key"], [])} for o in here]
        text = " ".join(text.split())[:100]
        found = self.look(self.short(text)) if flat(text) else Found()
        if re.fullmatch(r"[a-z0-9][a-z0-9+. -]+", text.lower()) and (found.guessed or not found.site) and not found.package:
            found.package = text.lower().replace(" ", "-")
        return found

    def short(self, text):
        """"discord app" and "vlc download" mean the app itself, unless that is a name or a known wish of its own."""
        name, less = flat(text), " ".join(w for w in text.split() if flat(w) not in FILLER)
        if flat(less) in ("", name) or self.kinds.get(stems(text, FILLER - SAY)) or flat(less) not in self.spelled() or any(n.startswith(name) for n in self.spelled()):
            return text
        return less

    def look(self, text, guess=True):
        name = flat(text)
        part, entry = self.names.get(name, ("", None))
        longer = False  # only a part of the words is known
        if not entry and (kind := self.kinds.get(stems(text, FILLER - SAY)) or self.kinds.get(stems(text))):
            part, entry = "kinds", kind
        ours, near = self.ours(text)
        found = self.ranked(text)
        if not entry and not any(flat(a["name"]).startswith(name) for a in found):  # "Visual Studio Code" isn't "Visual Studio"
            entry = catalog.instead_of(text, self.picks["instead"])
            part = "instead" if entry else ""
        note = site = ""
        begins = lambda a: flat(a["name"]).startswith(name) or any(w.startswith(name) for w in re.findall(r"\w+", a["name"].lower()))
        same = [a for a in found if flat(a["name"]) == name]
        game = None if entry or ours or same else self.game(name, not any(map(begins, found)))
        if not entry and not game and not ours and not near and not any(self.meant(a, text) for a in found):
            part, entry = self.inside(text)
            longer = True
        first = self.those(entry.get("use", ())) if entry else []
        if part == "instead":
            note = instead(entry, [*first, *(o for o in self.here if o["key"] == entry.get("own"))])
        elif part in ("aka", "tools", "sites"):
            note = entry.get("why", "")
        if entry:
            site = entry.get("site", "")
            if "own" in entry:
                ours = [o for o in self.here if o["key"] == entry["own"]] + [o for o in ours if o["key"] != entry["own"]]
        if game:
            note, first = game
            ours = [o for o in self.here if o["key"] == "valcon-gaming"]
        apps, seen = [], set()
        for a in [*(o for o in ours if flat(o["name"]) == name), *([] if part else same), *(ours if not part or "own" in entry else []), *first, *ours,
                  *filter(begins, found), *near, *found]:
            if a["key"] not in seen:
                seen.add(a["key"])
                apps.append(a)
        package = entry.get("package", "") if entry else ""
        if not apps and not note and not package and guess and self.whole:
            return self.guess(text)
        sure = len({a["key"] for a in [*first, *same, *(o for o in ours if flat(o["name"]) == name or entry and o["key"] == entry.get("own"))]})
        if longer and " " not in text:
            package, sure = "", 0  # "recon-ng" may be a package itself: find() looks for it
        return Found(apps[:60], note, site, sure, package)

    def those(self, keys):
        """These apps, Valcon's own programs among them, in this order."""
        have = {a["key"]: a for a in [*self.catalog.by_keys(keys), *self.here]}
        return [have[k] for k in keys if k in have]

    @staticmethod
    def meant(app, text):
        """Whether the app has these words, and not just longer ones that begin like them: "exe" isn't "exercise"."""
        words = {w for w in re.findall(r"[\w+]+", plain(text)) if w not in FILLER}
        return flat(app["name"]).startswith(flat(text)) or {*map(stem, words)} <= stems(f"{app['name']} {app['keywords']} {app['summary']}")

    def inside(self, text):
        """The program or the kind of app that a longer wish is about: "nikto scanner", "video call my family"."""
        words = re.findall(r"[\w+]+", plain(text))
        runs = ["".join(words[i:i + n]) for n in range(len(words) - 1, 0, -1) for i in range(len(words) - n + 1)]
        for run in runs:
            if len(run) > 3 and run not in FILLER and self.names.get(run, ("kinds",))[0] != "kinds":
                return self.names[run]
        wish, all_of_it = stems(text), stems(text, FILLER - SAY)
        likely = max((s for s in self.kinds if s <= all_of_it and s & wish and 2 * len(s) >= len(wish)), key=lambda s: (len(s), sum(map(len, s))), default=())
        if len(likely) == 1 and (near := self.names.get(flat(self.close(text)))):
            return near  # "epik games" is not about games
        return ("kinds", self.kinds[likely]) if likely else ("", None)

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
        if known := next((w for w in words if len(w) > 3 and w not in FILLER and self.spelled().get(flat(w), ("", 0))[1] >= 2), "") if len(words) > 1 else "":
            return self.look(known, False)  # "blender tutorial"
        if near := self.close(text):
            found = self.look(near, False)
            if found.apps or found.note:
                return Found(found.apps, f"Nothing is called “{text}”. This is for “{near}”.{' ' + found.note if found.note else ''}", found.site, guessed=True)
        return Found()

    def all(self):
        return self.catalog.rows("SELECT id, key, name FROM app")

    def spelled(self):
        """Every name that someone may have meant, as (how it is written, how well known it is)."""
        if self.spellings is None:
            self.spellings = {flat(o["name"]): (o["name"], 1) for o in self.here}
            for a in self.all():
                own = flat(a["name"])
                if self.known(a["key"]) >= self.spellings.get(own, ("", -1))[1]:
                    self.spellings[own] = a["name"], self.known(a["key"])
            for n in [*self.picks["games"]["own"], *self.picks["games"]["steam"]]:
                self.spellings[flat(n)] = n, 2
            for part in ("kinds", "aka", "tools", "instead", "sites"):
                for e in self.picks[part]:
                    for n in e["names"]:
                        written = re.search(re.escape(n), e.get("title", ""), re.I)
                        if len(n) > 3:
                            self.spellings[flat(n)] = written[0] if written else n if part == "kinds" or not n.islower() else n.title(), .5 if part == "kinds" else 3
        return self.spellings

    def close(self, text):
        """The best known name that is spelled almost like this one."""
        name, words, spelled = flat(text), re.findall(r"\w+", plain(text)), self.spelled()
        if len(name) < 4:
            return ""
        alike = lambda a, b: difflib.SequenceMatcher(None, a, b).ratio()

        def likely(near):
            """Numbers are never misspelled, the first letter seldom, letters often change places, and of several words each must be alike: "port scanner" isn't "QR Scanner"."""
            written, known = spelled[near]
            its, much = re.findall(r"\w+", plain(written)), alike(name, near)
            least = .85 if known < 1 or name[0] != near[0] or len(words) != len(its) else 0
            if much < least and sorted(name) != sorted(near) or re.findall(r"\d", name) != re.findall(r"\d", near) or len(words) == len(its) > 1 and min(map(alike, words, its)) < .6:
                return 0
            return much + .04 * known
        best = max(difflib.get_close_matches(name, spelled, 12, CLOSE), key=likely, default="")
        return spelled[best][0] if best and likely(best) else ""

    # Games that no list of apps has, because their own shops sell them.

    def game(self, name, short=False):
        """What to say about this game, and the shops for it. short: only a part of its name may be there."""
        picks = self.picks["games"]
        name = flat(picks["short"].get(name, name))
        if self.games is None:
            listed = {n: (n, "", "") for n in picks["own"]} | {n: (n, "", "steam") for n in picks["steam"]}
            ours = {flat(n): n for n in listed}
            try:
                told = json.loads(GAMES.read_text(encoding="utf-8"))
                at = {n: told["fields"].index(n) for n in ("name", "status", "number in Steam")}
                for g in told["games"]:
                    title = g[at["name"]]
                    known = ours.get(flat(title), "")
                    listed[known or title] = title, g[at["status"]], "" if known in picks["own"] else "steam" if g[at["number in Steam"]] or known in picks["steam"] else ""
            except (OSError, ValueError, KeyError, IndexError, TypeError):
                pass  # Valcon Gaming isn't here, or has another list by now
            self.games, self.parts = {flat(n): e for n, e in listed.items()}, {}
            for title, entry in listed.items():
                whole, parts = titles(title)
                for n in whole:
                    self.games.setdefault(n, entry)
                for n in parts:
                    self.parts.setdefault(n, entry)
        entry = self.games.get(name)
        if not entry and short and len(name) > 3:
            entry = self.parts.get(name) or len(name) > 7 and next((e for n, e in self.games.items() if n.startswith(name)), None)
        if not entry:
            return None
        title, status, shop = entry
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
