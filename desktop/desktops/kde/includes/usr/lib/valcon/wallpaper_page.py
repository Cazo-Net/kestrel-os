"""The Wallpapers page of Valcon Customize: Valcon's pictures and the user's own."""
import pathlib

from PySide6.QtCore import QSize, QStandardPaths, Qt
from PySide6.QtGui import QIcon, QImageReader, QPixmap
from PySide6.QtWidgets import (
    QButtonGroup, QFileDialog, QGridLayout, QHBoxLayout, QMessageBox, QPushButton, QScrollArea, QToolButton,
    QVBoxLayout, QWidget)

SIZE = QSize(200, 112)
COLUMNS = 3


def mark(cards, value):
    """Check the card with this value, and show that with more than a shade of gray."""
    for card in cards.buttons():
        chosen = card.property("value") == value
        card.setChecked(chosen)
        card.setText(("✓ " if chosen else "") + card.property("title"))


def thumbnail(path):
    """A picture cut to the shape of a card. Reading it at a small size keeps large photos quick."""
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    full = reader.size()
    if full.isValid():
        reader.setScaledSize(full.scaled(SIZE * 2, Qt.AspectRatioMode.KeepAspectRatioByExpanding))
    image = reader.read().scaled(SIZE, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
    return QPixmap.fromImage(image.copy((image.width() - SIZE.width()) // 2, (image.height() - SIZE.height()) // 2,
                                        SIZE.width(), SIZE.height()))


class WallpaperPage(QWidget):
    def __init__(self, heading, desktop, apply):
        """desktop is the valcon-desktop module, apply(*args) runs its command."""
        super().__init__()
        self.desktop, self.apply = desktop, apply
        self.pictures = {}
        self.cards = QButtonGroup(self)
        box = QVBoxLayout(self)
        box.setContentsMargins(24, 16, 24, 16)
        box.addLayout(heading)
        row = QHBoxLayout()
        add = QPushButton(QIcon.fromTheme("list-add"), "Add your own picture…")
        add.clicked.connect(self.add)
        self.remove = QPushButton(QIcon.fromTheme("edit-delete"), "Remove picture")
        self.remove.clicked.connect(self.ask_to_remove)
        row.addWidget(add)
        row.addWidget(self.remove)
        row.addStretch()
        box.addLayout(row)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        box.addWidget(self.scroll, 1)
        self.remove.setEnabled(False)

    def showEvent(self, event):
        super().showEvent(event)
        self.load()

    def load(self):
        """Show the pictures there are now, and mark the one in use."""
        now = self.desktop.wallpaper()
        own = self.desktop.own_pictures()
        theme = self.desktop.themes().get(self.desktop.current_theme(), {}).get("scheme")
        found = {str(p): p.stem for p in own}
        for name, folder in self.desktop.wallpapers().items():
            title = folder.name.removeprefix("Valcon")
            if folder.name == theme:   # first: it is the way back from any other picture
                found = {"theme": f"{title} (follows the theme)"} | found
            else:
                found[name] = title
        if found != self.pictures:
            self.pictures = found
            self.fill()
        mark(self.cards, now)
        self.remove.setEnabled(now in map(str, own))

    def fill(self):
        for card in self.cards.buttons():
            self.cards.removeButton(card)
        widget = QWidget()
        grid = QGridLayout(widget)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(14)
        for i, (value, title) in enumerate(self.pictures.items()):
            card = QToolButton()
            card.setCheckable(True)
            card.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            card.setIcon(QIcon(thumbnail(self.desktop.small_picture(value))))
            card.setIconSize(SIZE)
            short = card.fontMetrics().elidedText(title, Qt.TextElideMode.ElideMiddle, SIZE.width() - 20)
            card.setProperty("title", short.replace("&", "&&"))
            card.setProperty("value", value)
            card.clicked.connect(lambda _checked, v=value: self.apply("wallpaper", v))
            self.cards.addButton(card)
            grid.addWidget(card, i // COLUMNS, i % COLUMNS)
        grid.setRowStretch(grid.rowCount(), 1)
        grid.setColumnStretch(COLUMNS, 1)
        self.scroll.setWidget(widget)

    def add(self):
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.PicturesLocation)
        types = " ".join("*" + ending for ending in {*self.desktop.PICTURE_TYPES.values(), ".jpeg", ".tif"})
        path, _ = QFileDialog.getOpenFileName(self, "Add your own picture", folder, f"Pictures ({types})")
        if path:
            self.apply("wallpaper", path)

    def ask_to_remove(self):
        path = pathlib.Path(self.cards.checkedButton().property("value"))
        answer = QMessageBox.question(self, "Remove this picture?",
                                      f"“{path.stem}” goes to the trash, and the desktop shows the theme's own picture again. "
                                      "The file that you added it from stays where it is.")
        if answer == QMessageBox.StandardButton.Yes:
            self.apply("wallpaper-remove", path)
