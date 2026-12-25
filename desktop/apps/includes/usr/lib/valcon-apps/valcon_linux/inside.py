#!/usr/bin/python3 -I
"""The part behind the seal. As xdg-open it hands a web page out, and with "facts" it tells the name and the icon of an unpacked program.

Everything it says is treated as hostile outside, because the program could say the same.
"""
import base64
import configparser
import json
import os
import pathlib
import socket
import sys

ROOT, SIZE = pathlib.Path("/app/squashfs-root"), 128


def facts():
    said, icon = {}, ""
    entry = next(iter(sorted(ROOT.glob("*.desktop"))), None)
    if entry:
        file = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",), comment_prefixes=("#",))
        file.optionxform = str
        try:
            file.read_string(entry.read_text(errors="replace"))
            said = {"name": file.get("Desktop Entry", "Name", fallback=""), "about": file.get("Desktop Entry", "Comment", fallback="")}
            icon = file.get("Desktop Entry", "Icon", fallback="")
        except (configparser.Error, OSError):
            pass
    print(json.dumps(said), flush=True)
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    from PySide6.QtCore import QRect, QSize, Qt
    from PySide6.QtGui import QGuiApplication, QIcon, QImage, QPainter
    app = QGuiApplication([])   # pictures with text in them need one
    names = [f"{icon}.svg", f"{icon}.png", icon, ".DirIcon"] if icon else [".DirIcon"]
    for name in names:
        if (path := ROOT / name).is_file() and not (picture := QIcon(str(path)).pixmap(QSize(SIZE, SIZE), 1.0)).isNull():
            whole = QImage(SIZE, SIZE, QImage.Format.Format_RGBA8888)
            whole.fill(Qt.GlobalColor.transparent)
            painter, size = QPainter(whole), picture.size().scaled(SIZE, SIZE, Qt.AspectRatioMode.KeepAspectRatio)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            painter.drawPixmap(QRect((SIZE - size.width()) // 2, (SIZE - size.height()) // 2, size.width(), size.height()), picture)
            painter.end()
            print(json.dumps({**said, "icon": base64.b64encode(bytes(whole.constBits())).decode()}), flush=True)
            break
    del app


def ask(link):
    with socket.socket(socket.AF_UNIX) as door:
        door.settimeout(5)
        door.connect("/run/valcon/door")
        door.sendall(link.encode("utf-8", "replace")[:4000])


if __name__ == "__main__":
    if sys.argv[1:] == ["facts"]:
        facts()
    elif len(sys.argv) == 2 and sys.argv[1].startswith(("https://", "http://")):
        ask(sys.argv[1])
    else:
        sys.exit("Only web pages can be opened from here.")
