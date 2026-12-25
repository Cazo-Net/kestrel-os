#!/usr/bin/env python3
"""Turn the documentation of Valcon's website into the plain text that the assistant looks things up in.

    handbook.py SITE_DOCS_FOLDER

The folder has one index.html for each chapter. The website's pages are the source: correct a mistake there and run
this again, and do not edit the files in handbook/ by hand. What the pages lack belongs in the notes in knowledge/.
handbook/words.json has the words that people use for each part and that its text lacks, such as "snip". It is written by
hand: when a title changes, change it there too.
"""
import html.parser
import pathlib
import re
import sys

OUT = pathlib.Path(__file__).parent / "includes/usr/share/valcon-ai/handbook"
LEAVE_OUT = {"status", "how-it-works"}  # the state of the project, and its design
# How finished a part is, links to the next page, heads of tables, what shows only once the public download is open,
# and a sentence that is out of date: updates are on since 24 December 2026
LABELS = re.compile(r'<!--open-->.*?<!--/open-->|<span class="state.*?</span>|<p class="onward">.*?</p>|<div class="notice">.*?</div>'
                    r"|<thead>.*?</thead>| The service is built and not switched on yet\.", re.S)
# Where the pages are behind the system. Take a line out once the website says it right.
CORRECTIONS = {
    "Valcon can't run it as it is. Double-click its installer, and the store shows the same app for Valcon or the closest one.":
        'Double-click it. Valcon Store shows the same app for Valcon first, if there is one, and "Run it" runs the Windows program '
        "behind a seal. Drivers, the newest Office and Adobe's programs don't work.",
    "It never runs the installer.": 'It runs the Windows program only when you press "Run it" or "Run the Windows version".',
    "With a Windows installer in place of that, it shows the matching app.":
        "With a Windows program in place of that, it shows the matching app, and can run the file.",
    "Make the next restart one for games with strict anti-cheat.":
        "Needs the account for games first. Checks this computer and, if it fits, makes the next restart one for games with strict anti-cheat.",
    "\n- `gitleaks dir -s .`: Scan a folder that is not a git project at all.": "",  # this version has no "dir"
    "Wallpaper: one of 15, or your own picture.": "Wallpaper: one of Valcon's, or your own picture.",
    "An installation needs a disk of 20 GB or more.": "An installation needs a disk of 12 GB or more; 20 GB is better.",
    "- Disk: 20 GB or more": "- Disk: 12 GB or more; 20 GB is better",
    "You install the rest with `sudo apt update && sudo apt upgrade`.":
        'You install the rest in Settings, Security, Updates, "Install all", or with `sudo apt update && sudo apt upgrade`.',
    " In the version that is being finished": "",
    "Ctrl+1 to Ctrl+4: Overview, traffic, programs, connections": "Ctrl+1 to Ctrl+5: Overview, traffic, programs, connections, processor",
    "- Ctrl+R, Ctrl+S: On the traffic page: record, or save a table": "- Ctrl+R, Ctrl+S, Ctrl+H: On the traffic page: record, save a table, history",
    "Save power, balanced or full speed": "Save power, balanced or full power",
    "\n### Time and language\n": """
### Games
`valcon-settings games`. Game mode, frame limit, frame counter, your games, and "Does my game run?".
### Time and language
"""}
BLOCKS = {"p", "li", "tr", "dt", "h2", "h3", "h4", "pre", "div"}


class Page(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.lines, self.text, self.inside, self.code = [], "", False, False

    def end_line(self, start=""):
        text = self.text.strip("\n") if self.code else re.sub(r"\s+", " ", self.text).strip(" :")
        if text:
            self.lines.append(text)
        self.text = start

    def handle_starttag(self, tag, attributes):
        if tag == "article":
            self.inside = True
        elif tag in BLOCKS:
            self.end_line({"h2": "## ", "h3": "### ", "h4": "**", "li": "- ", "dt": "- ", "tr": "- "}.get(tag, ""))
            self.code = tag == "pre"
            if self.code:
                self.lines.append("```")
        elif tag == "code" and not self.code:
            self.text += "`"
        elif tag == "kbd":
            self.text += "+" if self.text.endswith("\1") else ""
        elif tag in ("td", "dd") or (tag == "span" and self.text.startswith("- ")):
            self.text += ": "

    def handle_endtag(self, tag):
        if tag == "article":
            self.end_line()
            self.inside = False
        elif tag == "pre":
            self.end_line()
            self.lines.append("```")
            self.code = False
        elif tag in ("p", "li", "tr", "h2", "h3", "h4"):
            self.end_line()
        elif tag == "code" and not self.code:
            self.text += "`"
        elif tag == "kbd":
            self.text += "\1"  # a key directly before another one: they are pressed together

    def handle_data(self, data):
        if self.inside:
            if self.text.endswith("\1") and data.strip():
                self.text = self.text[:-1]
            elif self.text.endswith("\1"):
                return
            self.text += data


def convert(page):
    parser = Page()
    parser.feed(LABELS.sub("", page))
    return "\n".join(line.replace("\1", "") for line in parser.lines).replace("’", "'")


if __name__ == "__main__":
    left = set(CORRECTIONS)
    OUT.mkdir(parents=True, exist_ok=True)
    for path in sorted(pathlib.Path(sys.argv[1]).glob("*/index.html")):
        if path.parent.name not in LEAVE_OUT:
            title = re.search(r"<h1[^>]*>(.*?)</h1>", path.read_text(), re.S)
            title = re.sub(r"<[^>]+>", "", title[1]).strip().replace("’", "'") if title else path.parent.name
            text = convert(path.read_text())
            for old, new in CORRECTIONS.items():
                if old in text:
                    text = text.replace(old, new)
                    left.discard(old)
            (OUT / f"{path.parent.name}.md").write_text(f"# {title}\n{text}\n")
    for old in left:
        print("No longer on the website, take the correction out:", old)
