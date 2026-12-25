"""Valcon Gaming's own answer about the games that a question names. A small model would guess whether they run here.

Many games have names that are usual words, such as Rust or Last Year. Those count only where the question is about playing them.
"""
import functools
import re
import sys
import unicodedata

from .text import defuse, line

FOLDERS = ["/usr/lib/valcon-apps", "/usr/lib/valcon-gaming"]
STREAMS = "https://www.nvidia.com/en-us/geforce-now/games/"
ROMAN = {"ii": "2", "iii": "3", "iiii": "4", "iv": "4", "v": "5", "vi": "6", "vii": "7", "viii": "8", "xiv": "14"}
SHORT = {"cod": "call of duty", "gta": "grand theft auto", "csgo": "counter strike global offensive",
         "counterstrike": "counter strike"}
WITH_NUMBER = {"cs": "counter strike", "bf": "battlefield", "mw": "modern warfare", "bo": "black ops"}  # "bf 6", but not "bf"
CALLED = {"pubg": "pubg battlegrounds", "tarkov": "escape from tarkov", "warzone": "call of duty warzone", "gta online": "grand theft auto 5",
          "siege": "rainbow six siege", "r6": "rainbow six siege", "r6 siege": "rainbow six siege", "cs go": "counter strike global offensive",
          "counter strike 1.6": "counter strike", "hunt showdown": "hunt showdown 1896"}
SERIES = ("grand theft auto", "battlefield", "overwatch", "destiny", "apex")  # no game on the list is called only this
# These names mean the game in every question.
CLEAR = re.compile(r"call of duty|(modern warfare|black ops|battlefield) \d|grand theft auto|counter strike|cs go|pubg|fortnite|valorant|roblox|fivem|warzone|"
                   r"(escape from )?tarkov|apex legends|overwatch 2|helldivers|genshin impact|league of legends|rainbow six|dota 2|day ?z$|warframe|"
                   r"world of warcraft|elden ring|sea of thieves|marvel rivals|arc raiders|destiny 2|war thunder|rocket league|dead by daylight|hunt showdown")
GAMING = re.compile(r"\b(games?|gaming|gamers?|steam|proton|(anti ?)?cheats?|multiplayer|battleye|geforce now)\b")
MAKING = re.compile(r"\b(code|coding|compiler?|cargo|crates?|programming|program in|toolchain|rustup|rustc|develop\w*|writ(e|ing|ten)|engine)\b")
BEFORE = re.compile(r"\b(play|playing|run|running|start|launch|install|the game|games like)$")
ASKED = re.compile(r"\b(does|doesnt|do|can|cant|will|wont|is|isnt|could|if|whether|why)( the game)?$")
AFTER = re.compile(r"(game|runs?|works?|starts?|launch|crash(es)?|playable|supported|allowed|use|need|have)\b")
HERE = r"( (here|now|(on|with|in) (valcon|linux|steam|proton|it|(this|my) \w+)( os)?))*$"
PLAIN = re.compile(r"(?:(?:hi|hey|hello|so|and|ok) )?(?:does|will|can|could|is)(?: the game)? @ (?:run|work|start|playable|supported)" + HERE
                   + r"|(?:can|could) (?:i|you|we) (?:run|play) @" + HERE)


def words(text):
    """The words and numbers of a name or a question, without what people write differently."""
    text = unicodedata.normalize("NFKD", re.sub("[™®©'’]", "", text)).casefold()
    found = []
    for word in re.findall(r"[^\W\d_]+|\d+", "".join(c for c in text if not unicodedata.combining(c))):
        found += SHORT.get(word, ROMAN.get(word, word)).split()
    return [w for i, word in enumerate(found) for w in (WITH_NUMBER.get(word, word) if found[i + 1:] and found[i + 1].isdigit() else word).split()]


def gaming():
    """Valcon Gaming's module, or None where it is not installed."""
    sys.path += [f for f in FOLDERS if f not in sys.path]  # last, so that nothing there takes another module's place
    try:
        import can_run
        return can_run if can_run.LIST.is_file() else None
    except ImportError:
        return None


@functools.cache
def index(can_run):
    """What the games are called: {its words: games}, and {the name in one piece: (its words, how many it has)}."""
    exact, called = {}, {}
    for game in can_run.known()[0]:
        name = re.sub(r"\s*\([^)]*\)\s*$", "", game.name) or game.name  # without a year or a country
        name = re.sub(r"^(Tom Clancy.s|EA SPORTS\W*) ", "", name)
        key = words(name)
        exact.setdefault(" ".join(key), []).append(game)
        for one in (key, words(name.partition(":")[0])):
            called.setdefault("".join(one), (" ".join(one), len(one)))
        if key[:3] == ["call", "of", "duty"] and len(key) > 4:  # "Black Ops 6"
            called.setdefault("".join(key[3:]), (" ".join(key), len(key) - 3))
    for name, full in [*CALLED.items(), *((one, one) for one in SERIES)]:
        called["".join(words(name))] = full, len(words(name))
    called.pop("", None)
    return exact, called


def meant(asked, start, end):
    """Whether this part of the question is a game's name, and not a usual word."""
    name, before, after = " ".join(asked[start:end]), " ".join(asked[:start]), " ".join(asked[end:])
    if CLEAR.match(name):
        return True
    rest = f"{before} @ {after}".strip()
    if MAKING.search(rest):
        return False
    if PLAIN.fullmatch(rest) or re.search(r"\bplay(ing)?$", before):
        return True
    return bool(GAMING.search(rest) and (end - start > 2 or re.search(r"\w \d", name) or BEFORE.search(before) or ASKED.search(before) and AFTER.match(after)))


def named(question, can_run):
    """The names of games in a question, each as the words that the list has for it."""
    _exact, called = index(can_run)
    asked, found, at = words(question[:2000]), [], 0
    longest = max(count for _name, count in called.values())
    while at < len(asked):
        for end in range(min(len(asked), at + longest), at, -1):
            name, count = called.get("".join(asked[at:end]), ("", 0))
            if count >= end - at:  # "in version" is not Inversion
                more = asked[end:end + 2]
                other = more and more[0].isdigit() and len(more[0]) < 3 and more[1:] not in (["fps"], ["hz"])  # a part that the list doesn't have
                if not other and meant(asked, at, end):
                    found.append(name)
                at = end - 1
                break
        at += 1
    return list(dict.fromkeys(found))


def answer(name, can_run):
    """The note about one name. A name that several games share gets all of them, because the answer can differ."""
    exact, _called = index(can_run)
    own = exact.get(name, [])
    games = own + [game for key, some in exact.items() if key.startswith(name + " ") for game in some]
    runs = [game.name for game in games if game.status == "runs"]
    fails = [game for game in games if game.status != "runs"]
    one = len(games) == 1 or own and not (runs and fails)  # a game speaks for its series if all of them have the same answer
    game = games[0] if one else (fails or games)[0]
    verdict = can_run.judge(can_run.Found(game, game.name, game.guards))
    if one:
        said = [f"The game {game.name}: {verdict.title}. Anti-cheat: {can_run.listed(game.guards) if game.guards else 'none known'}. {verdict.text}"]
        said += [f"Not met on this computer: {what}. {todo}" for what, todo in verdict.missing]
        said += [f"Maybe not met on this computer: {what}. {text}" for what, text in getattr(verdict, "doubts", [])]      # an older Valcon Gaming has none
    else:
        said = ["Several games have this name, and each has its own answer. Say which ones run, and ask which one is meant."]
        said += [f"Don't run on Linux: {', '.join(game.name for game in fails)}."] if fails else []
        said += [f"Run on Linux: {', '.join(runs)}."] if runs else []
        said.append("If the one that is meant is not named here, say that the list doesn't have it.")
    if verdict.ways:
        said.append(f"Allowed ways to play {'those that do not run' if fails and not one else 'it'}: {'; '.join(words for _key, words in verdict.ways)}.")
    if verdict.answer in (can_run.NO, can_run.UNKNOWN) and not any(key == "geforcenow" for key, _words in verdict.ways):
        said.append(f"GeForce NOW may have it: {STREAMS}")
    return "\n".join(defuse(line(part, 1500)) for part in said)


def notes(question):
    """What Valcon Gaming knows about the games in a question, or ""."""
    try:
        if not (can_run := gaming()) or not (found := named(question, can_run)):
            return ""
        return (f"Valcon Gaming's own answer, from a list that players keep, last changed on {can_run.known()[1]}. A game's update can change it. "
                "Pass it on as it is. There is no allowed way around an anti-cheat, so never suggest one.\n"
                + "\n".join(answer(name, can_run) for name in found[:3]))
    except Exception:  # a broken list or a missing part of Valcon Gaming must not stop the assistant
        return ""
