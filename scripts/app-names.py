#!/usr/bin/env python3
"""Write the names of Valcon's own apps into every file that can't read them while it runs.

    scripts/app-names.py           write them
    scripts/app-names.py --check   only say what is out of step, and end with 1 if anything is

The one place for the names is desktop/desktops/kde/includes/usr/lib/valcon/names.json. Python reads it while it
runs, through valcon_names.py beside it. Everything else is written here:

- the entries of the apps (.desktop): Name, GenericName and Keywords,
- the short names in the bar, the launcher and the home screen (apps.js),
- the few places that say an app's name in a way of their own, such as "Inspect with Fahson" in the menu of a file,
- the table of names in desktop/README.md,
- and every text that still has one of an app's old names, such as a sentence in a message.

To change a name: in names.json, write the new "name" and add the one it had to "old", in that one line. Then run
this. An old name must be one that nothing else is called: "Matjon" is, "Settings" is not, because pages and buttons
have that word too. After such a change look through the texts yourself.
"""
import json
import pathlib
import re
import subprocess
import sys

TOP = pathlib.Path(__file__).resolve().parent.parent
NAMES = "desktop/desktops/kde/includes/usr/lib/valcon/names.json"
SHORT = "desktop/desktops/kde/includes/usr/lib/x86_64-linux-gnu/qt6/qml/com/cazonet/valcon/apps.js"
README = "desktop/README.md"

# The entries that carry an app's name, in the Start menu, the search and the list of programs that start by themselves.
ENTRIES = {
    "store": ["desktop/apps/includes/usr/share/applications/valcon-store.desktop"],
    "files": ["desktop/apps/includes/usr/share/applications/valcon-files.desktop"],
    "editor": ["desktop/apps/includes/usr/share/applications/valcon-editor.desktop"],
    "vault": ["desktop/apps/includes/usr/share/applications/valcon-vault.desktop"],
    "netscan": ["desktop/apps/includes/usr/share/applications/valcon-netscan.desktop"],
    "backup": ["desktop/apps/includes/usr/share/applications/valcon-backup.desktop"],
    "camera": ["desktop/apps/includes/usr/share/applications/valcon-camera.desktop"],
    "monitor": ["desktop/apps/includes/usr/share/applications/valcon-monitor.desktop"],
    "recon": ["desktop/recon/includes/usr/share/applications/valcon-recon.desktop"],
    "inspector": ["desktop/inspector/includes/usr/share/applications/valcon-inspector.desktop"],
    "sandbox": ["desktop/sandbox/includes/usr/share/applications/valcon-sandbox.desktop"],
    "ai": ["desktop/ai/includes/usr/share/applications/valcon-ai.desktop"],
    "settings": ["desktop/settings/includes/usr/share/applications/valcon-settings.desktop"],
    "security": ["desktop/security/includes/usr/share/applications/valcon-security.desktop"],
    "privacy": ["desktop/privacy/includes/usr/share/applications/valcon-privacy.desktop"],
    "customize": ["desktop/desktops/kde/includes/usr/share/applications/valcon-customize.desktop"],
    "gaming": ["desktop/gaming/includes/usr/share/applications/valcon-gaming.desktop", "desktop/gaming/includes/usr/share/valcon-gaming/home.desktop"],
    "storage": ["desktop/storage/includes/usr/share/applications/valcon-storage.desktop", "desktop/storage/includes/etc/xdg/autostart/valcon-storage.desktop"],
    "welcome": ["desktop/desktops/kde/includes/usr/share/applications/valcon-welcome.desktop", "desktop/desktops/kde/includes/etc/xdg/autostart/valcon-welcome.desktop"],
    "setup": ["desktop/setup/includes/etc/xdg/autostart/valcon-after-setup.desktop"],
}

# Other places that hold a name and that Python can't fill in while it runs: the file, a pattern whose group is the name, the app.
PLACES = (
    ("desktop/ai/includes/usr/lib/valcon-ai/valcon_ai/config.py", r'DEFAULTS = \{"name": "([^"]*)"', "ai"),
    ("desktop/ai/includes/etc/valcon-ai/config.toml", r'(?m)^name = "([^"]*)"', "ai"),
    ("desktop/apps/includes/usr/share/applications/valcon-open.desktop", r"(?m)^Name=Open with (.*)$", "store"),
    ("desktop/inspector/includes/usr/share/kio/servicemenus/valcon-inspector.desktop", r"(?m)^Name=Inspect with (.*)$", "inspector"),
    ("desktop/privacy/includes/usr/share/plasma/plasmoids/com.cazonet.valcon.privacy/metadata.json", r'"Name": "([^"]*)",\n\s*"Version"', "privacy"),
    ("desktop/gaming/includes/usr/bin/valcon-gaming", r'"--app-name=([^"]*)"', "gaming"),
    ("desktop/gaming/includes/usr/bin/valcon-gaming", r'"--expire-time=0", "--", "([^"]*)"', "gaming"),
    ("desktop/gaming/includes/usr/lib/valcon-gaming/keep_awake.py", r'Awake\("([^"]*)", SCREEN\)', "gaming"),
    ("desktop/security/includes/usr/bin/valcon-security", r'"susssasa\{sv\}i", "([^"]*)", "0", "valcon-security"', "security"),
    ("desktop/security/includes/usr/bin/valcon-security", r"Open (.*) to allow it", "security"),
    ("desktop/setup/includes/usr/lib/valcon-setup/after-login", r'notify-send -a "([^"]*)" -i firefox-esr', "settings"),
    ("desktop/setup/includes/usr/lib/valcon-setup/after-login", r'notify-send -a "([^"]*)" -i valcon-gaming', "gaming"),
    ("desktop/setup/includes/usr/lib/valcon-setup/enable", r"Name=([^\\]*)\\nExec", "setup"),
)

# Where an old name stays, and why. Paths are from the top of the repository; a path that ends in / is a folder.
LEFT = (
    NAMES, "scripts/app-names.py", "desktop/tests/test_names.py",
    # The assistant's own texts, which its own work changes. Its entry and its window are done.
    "desktop/ai/", "desktop/undo/includes/usr/share/valcon-ai/",
    "desktop/tools/",                                      # the tools' packages are renamed by other work
    # Only read while an image is built, and an update can't carry a change of them (packaging/update-files.sh).
    "packaging/", "desktop/desktops/kde/prepare.sh", "desktop/desktops/kde/light/generate.py", "desktop/desktops/kde/startup/generate.py",
    "desktop/apps/art/glass.py", "desktop/recon/x11/build.sh",
    # Comments in files in /etc, which an update leaves alone.
    "desktop/apps/includes/etc/xdg/valcon-editorrc", "desktop/settings/includes/etc/firewalld/zones/public.xml",
    "desktop/settings/includes/etc/grub.d/46_valcon-lock", "desktop/vm/includes-ssd/etc/xdg/powerdevilrc",
)
LEFT_NAMED = re.compile(r"/hooks/|/results[^/]*/|\.log$")    # hooks: as prepare.sh. Results: what a test once recorded
# Lines that keep an old name: a folder on the user's backup disk, marks in files that the system already wrote and
# compares with, and what the scanner calls itself to the devices that it asks.
KEPT = re.compile(r'FOLDER = "Valcon Backup"|“Valcon Backup”|`Valcon Backup`|/Valcon Backup|(Written|Added|[Mm]ounted) by (the )?Valcon |User-Agent: Valcon ')


def names():
    return json.loads((TOP / NAMES).read_text(encoding="utf-8"))


def old_names(all_names):
    """A pattern for every old name, the longest first, and what each is called now."""
    now = {old: app["name"] for app in all_names.values() for old in app["old"]}
    # Not inside a longer word, but also after the "\n" of a text in a program.
    return re.compile(r"(?:(?<![\w-])|(?<=\\[nt]))(" + "|".join(re.escape(old) for old in sorted(now, key=len, reverse=True)) + r")(?![\w-])"), now


def texts():
    """Every text of the repository in which the names have to be right."""
    listed = subprocess.run(["git", "-C", str(TOP), "ls-files", "-z", "--cached", "--others", "--exclude-standard"], check=True, capture_output=True, text=True).stdout.split("\0")
    for path in filter(None, listed):
        if LEFT_NAMED.search(path) or any(path == left or (left.endswith("/") and path.startswith(left)) for left in LEFT):
            continue
        file = TOP / path
        if file.is_symlink() or not file.is_file():
            continue
        try:
            yield path, file.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue      # a picture, a font, a sound


def entry(text, app):
    """A .desktop file with the app's name. The plain word and the old names find it in a search."""
    head, mark, rest = text.partition("\n[Desktop Action")      # the entry itself ends where its first action starts
    head = re.sub(r"(?m)^Name=.*$", f"Name={app['name']}", head, count=1)
    if app["word"]:
        if re.search(r"(?m)^GenericName=", head):
            head = re.sub(r"(?m)^GenericName=.*$", f"GenericName={app['word']}", head, count=1)
        else:
            head = re.sub(r"(?m)^(Name=.*)$", rf"\1\nGenericName={app['word']}", head, count=1)
    found = re.search(r"(?m)^Keywords=(.*)$", head)
    if found:
        have = [word for word in found[1].split(";") if word]
        wanted = [w.lower() for w in [app["word"], *app["old"]] if w]
        added = [word for word in wanted if word not in have]
        head = head[:found.start(1)] + ";".join(have + added) + ";" + head[found.end(1):]
    return head + mark + rest


def short(text, all_names):
    """apps.js: a made-up name is short enough to stand under an icon."""
    block = re.search(r"(?s)const names = \{.*?\n\};", text)
    lines = block[0]
    for key, app in all_names.items():
        if app["word"]:
            lines = re.sub(rf'(?m)^(\s*"valcon-{key}": )"[^"]*",$', lambda m: f'{m[1]}{json.dumps(app["name"])},', lines)
    return text[:block.start()] + lines + text[block.end():]


def table(text, all_names):
    """The table in the README, between its two marks."""
    rows = ["| Name | What it is | Called before | Command |", "| --- | --- | --- | --- |"]
    for key, app in all_names.items():
        command = {"storage": "valcon-storage-window", "setup": "", "ai": "valcon-ai window"}.get(key, f"valcon-{key}")
        rows.append(f"| {app['name']} | {app['word'] or app['name']} | {', '.join(app['old'])} | {f'`{command}`' if command else ''} |")
    return re.sub(r"(?s)(<!-- names -->\n).*?(<!-- /names -->)", lambda m: m[1] + "\n".join(rows) + "\n" + m[2], text)


def renamed(text, pattern, now):
    """A text with today's names for the old ones, but for the lines that keep one and for the README's table."""
    lines, table_open = [], False
    for line in text.split("\n"):
        table_open = "<!-- names -->" in line or (table_open and "<!-- /names -->" not in line)
        lines.append(line if table_open or KEPT.search(line) else pattern.sub(lambda m: now[m[1]], line))
    return "\n".join(lines)


def main():
    check = sys.argv[1:] == ["--check"]
    if sys.argv[1:] and not check:
        sys.exit(__doc__)
    all_names = names()
    pattern, now = old_names(all_names)
    have = dict(texts())
    for path in [*sum(ENTRIES.values(), []), *(path for path, _pattern, _key in PLACES)]:      # also where the texts leave them out
        have.setdefault(path, (TOP / path).read_text(encoding="utf-8"))
    wanted = {path: renamed(text, pattern, now) for path, text in have.items()}
    for key, paths in ENTRIES.items():
        for path in paths:
            wanted[path] = entry(wanted[path], all_names[key])
    wanted[SHORT] = short(wanted[SHORT], all_names)
    for path, pattern, key in PLACES:
        found = re.search(pattern, wanted[path])
        if not found:
            sys.exit(f"{path} no longer has the place for the name of {key}: {pattern}")
        wanted[path] = wanted[path][:found.start(1)] + all_names[key]["name"] + wanted[path][found.end(1):]
    wanted[README] = table(wanted[README], all_names)
    wrong = []
    for path, new in sorted(wanted.items()):
        if have[path] == new:
            continue
        differing = [n for n, (a, b) in enumerate(zip(have[path].split("\n"), new.split("\n")), 1) if a != b]
        wrong.append(f"{path}:{differing[0] if differing else 1}")
        if not check:
            (TOP / path).write_text(new, encoding="utf-8")
    for place in wrong:
        print(("out of step: " if check else "written: ") + place)
    if check and wrong:
        sys.exit(1)
    print(f"{len(wrong)} files written. The apps in C++ have to be compiled again if a file in desktop/apps/native is among them." if wrong
          else "All names are as names.json has them.")


if __name__ == "__main__":
    main()
