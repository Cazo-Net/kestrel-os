"""What a search found: single settings first, then pages and KDE's own pages."""
from system import open_module
from widgets import Page, button


# Words that people type along, and that no setting is about. "windows" is what some call their computer.
SMALL = {"a", "and", "change", "do", "how", "i", "in", "my", "of", "off", "or", "pc", "set", "setting", "settings", "the", "this", "to", "turn", "windows"}


def score(words, title, rest):
    """How well something fits the words, or 0 when a word is missing."""
    title, everything = title.lower(), f"{title} {rest}".lower()
    if not all(word in everything for word in words):
        return 0
    return 1 + sum((3 if title.startswith(word) else 2) for word in words if word in title)


class Results(Page):
    name, title, icon, again = "results", "Search", "edit-find-symbolic", 0

    def build(self):
        self.found = []
        self.list = self.card()

    def show_for(self, words):
        said = words.lower().split()
        wanted = [word for word in said if word not in SMALL] or said
        hits = []
        claimed = set()
        for page in self.window_.pages.values():
            fit = score(wanted, page.title, page.words)
            if fit:
                hits.append((fit + 1, page.title, page.note or self.window_.place(page), page.icon, lambda p=page: self.window_.open(p.name)))
            for row in page.rows():
                if page.name in ("everything", "overview") or not row.available or not row.card.enabled_here:
                    continue
                fit = score(wanted, row.title_text, row.words)
                if fit:
                    where = self.window_.place(page) + (", advanced" if row.advanced else "")
                    hits.append((fit, row.title_text, where, page.icon, lambda r=row: self.window_.open_row(r)))
            claimed.update(module for module, _words in page.more)
        for module, (title, note, more, icon) in self.window_.modules.items():
            fit = score(wanted, title, f"{note} {more}")
            if fit and module not in claimed:
                hits.append((fit - 0.5, title, note, icon, lambda m=module: open_module(m)))
        hits.sort(key=lambda hit: -hit[0])
        self.found = [hit[4] for hit in hits]
        self.list.replace_rows([])
        for _fit, title, where, icon, go in hits[:25]:
            self.list.row(title, where, button("Open", go), icon=icon)
        self.list.arrange()
        self.say("" if hits or self.window_.builder.isActive() else f"No setting matches “{words.strip()}”.")
