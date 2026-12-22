"""All of KDE's settings pages in one list, so that nothing is out of reach."""
from system import open_module
from widgets import Page, button


class Everything(Page):
    only_advanced = True
    name, title, icon, again = "everything", "All settings", "configure-symbolic", 0
    note = "Every settings page on this computer, from A to Z, with all details."
    words = "advanced system settings kde plasma control panel everything"

    def build(self):
        card = self.card()
        for module, (title, note, words, icon) in sorted(self.window_.modules.items(), key=lambda item: item[1][0].lower()):
            card.row(title, note, button("Open", lambda m=module: self.do(lambda: open_module(m))), words=words, icon=icon)
