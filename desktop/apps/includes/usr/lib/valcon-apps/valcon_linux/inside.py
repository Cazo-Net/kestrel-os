#!/usr/bin/python3 -I
"""The part behind the seal. As xdg-open it hands a web page out, and with "facts" it tells what an unpacked program says of itself,
or with "name" all but its icon.
With "run" it starts one and stays until everything that it started is over. Programs without the seal are started like that too.

Everything it says is treated as hostile outside, because the program could say the same.
"""
import base64
import configparser
import ctypes
import json
import os
import pathlib
import signal
import socket
import subprocess
import sys

ROOT, SIZE = pathlib.Path("/app/squashfs-root"), 128


def facts(icon_too=True):
    said, icon = {}, ""
    entry = next(iter(sorted(ROOT.glob("*.desktop"))), None)
    if entry:
        file = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",), comment_prefixes=("#",))
        file.optionxform = str
        try:
            file.read_string(entry.read_text(errors="replace"))
            said = {"name": file.get("Desktop Entry", "Name", fallback=""), "about": file.get("Desktop Entry", "Comment", fallback=""),
                    "terminal": file.get("Desktop Entry", "Terminal", fallback="").strip().lower() == "true",
                    "game": "Game" in file.get("Desktop Entry", "Categories", fallback="").split(";")}
            icon = file.get("Desktop Entry", "Icon", fallback="")
        except (configparser.Error, OSError):
            pass
    print(json.dumps(said), flush=True)
    if not icon_too:
        return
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


def run(path):
    """Many programs start another one and end. That one becomes a child of this process, and is waited for too."""
    signal.signal(signal.SIGINT, lambda *_: None)   # Ctrl+C is meant for the program
    ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)   # PR_SET_CHILD_SUBREAPER
    first, code = subprocess.Popen([path]).pid, 1
    while True:
        try:
            ended, status = os.wait()
        except ChildProcessError:
            return code if code >= 0 else 0 if code == -signal.SIGTERM else 128 - code
        if ended == first:
            code = os.waitstatus_to_exitcode(status)


def ask(link):
    with socket.socket(socket.AF_UNIX) as door:
        door.settimeout(5)
        door.connect("/run/valcon/door")
        door.sendall(link.encode("utf-8", "replace")[:4000])


if __name__ == "__main__":
    if sys.argv[1:] in (["facts"], ["name"]):
        facts(sys.argv[1] == "facts")
    elif len(sys.argv) == 3 and sys.argv[1] == "run":
        sys.exit(run(sys.argv[2]))
    elif len(sys.argv) == 2 and sys.argv[1].startswith(("https://", "http://")):
        ask(sys.argv[1])
    else:
        sys.exit("Only web pages can be opened from here.")
