"""What Valcon's own apps and parts are called. Only the system itself is called Valcon.

names.json beside this file is the one place for the names: "name" is what people read, "word" the plain word that
stays beside a made-up name ("Darjon", the "Files"), and "old" every name that the app had before. To change a name,
change its line there and run scripts/app-names.py, which also writes it into the files that can't read this one.
"""
import json
import pathlib

ALL = json.loads(pathlib.Path(__file__).with_name("names.json").read_text(encoding="utf-8"))


def name(app):
    """The name of an app: "Darjon"."""
    return ALL[app]["name"]


def word(app):
    """The plain word for an app with a made-up name: "Files". Empty for the others."""
    return ALL[app]["word"]


def both(app):
    """Name and plain word on one line, for a place with room: "Darjon (Files)"."""
    return f"{name(app)} ({word(app)})" if word(app) else name(app)
