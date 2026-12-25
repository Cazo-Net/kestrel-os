"""Notices what deserves a look in the traffic: a program that uses the network for the first time, one that reaches a
network it never used, and connections that are not protected.

To know what is new, it must know what was there. It keeps that as fingerprints with a secret key,
in one file that only the user can read. They can be compared, but they don't say who talked to whom.
"""
import contextlib
import hashlib
import json
import os
import secrets
import socket
import time
from collections import deque
from pathlib import Path
from typing import NamedTuple

from valcon_apps.ui import plain

from . import model, seals

LEARN = 600         # seconds that it counts before it calls anything new
SAVE = 60           # seconds between two times that it writes down what is new
MANY = 50_000       # fingerprints before the oldest half goes


class Finding(NamedTuple):
    """Something that deserves a look."""
    when: float
    app: object
    name: str        # of the other computer
    words: str
    urgent: bool     # whether to tell the user while the window is closed


class Watch:
    FILE = Path.home() / ".local/share/valcon-monitor/known.json"

    def __init__(self):
        self.findings = deque(maxlen=200)
        self.told, self.done = set(), {}      # what was said, and the talks that were looked at with what was known of them then
        self.waiting = []                     # findings that the user was not told about yet
        self.key, self.beats, self.known = secrets.token_hex(16), 0, {}    # fingerprint: when it was first there, in counted seconds
        self.changed = False
        with contextlib.suppress(OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError, RecursionError):
            if self.FILE.stat().st_size < 10_000_000:
                kept = json.loads(self.FILE.read_text())
                key, beats, known = str(kept["key"]), int(kept["seconds"]), {str(k): int(v) for k, v in kept["known"].items()}
                hashlib.blake2b(key=bytes.fromhex(key))   # whether it can be one
                self.key, self.beats, self.known = key, beats, known

    @property
    def learning(self):
        """Seconds until it knows enough to call something new."""
        return max(0, LEARN - self.beats)

    def is_new(self, *what):
        """Whether this was never there before. From now on it was. Nothing is new for something that is itself only just known."""
        mark = hashlib.blake2b(repr(what).encode(errors="replace"), key=bytes.fromhex(self.key), digest_size=9).hexdigest()
        if mark in self.known:
            return False
        if len(self.known) >= MANY:
            for old in list(self.known)[:MANY // 2]:
                del self.known[old]
        self.known[mark] = self.beats
        self.changed = True
        return True

    def age(self, *what):
        """For how many counted seconds something is known."""
        mark = hashlib.blake2b(repr(what).encode(errors="replace"), key=bytes.fromhex(self.key), digest_size=9).hexdigest()
        return self.beats - self.known.get(mark, self.beats)

    def look(self, traffic, talks):
        """Once a second, at the talks in which something moved."""
        self.beats += 1
        for talk in talks:
            state = talk.links, talk.seal, len(talk.addresses)
            if self.done.get(talk) != state:
                self.done[talk] = state
                self.judge(traffic, talk)
        if len(self.done) > 5000:
            self.done.clear()
        if self.beats % SAVE == 0:
            self.save()

    def judge(self, traffic, talk):
        app = talk.app
        if app.key in ("kernel", "rest") or not talk.addresses:
            return
        place, address = traffic.place(talk), next(iter(talk.addresses))
        owner, code = traffic.owners.find(address)
        network = f"{owner}, {code}" if owner and code else owner or place
        learned, file = not self.learning, next(iter(app.files), "")
        if file.startswith(model.TEMPORARY):
            self.say(talk, "temporary", f"{app.title} runs from a temporary folder and talks to {place}. Installed programs don't.", True)
        if self.is_new("app", app.key):
            if learned:
                self.say(talk, "app", f"{app.title} uses the network for the first time. It talks to {place}.", not app.in_terminal)
            self.is_new("network", app.key, network, talk.incoming)
        elif not app.is_browser and not app.in_terminal and self.is_new("network", app.key, network, talk.incoming) and learned and self.age("app", app.key) >= LEARN:
            if not talk.incoming:
                self.say(talk, network, f"{app.title} reached a network that it never used before: {network} ({place}).", True)
            elif any(protocol == socket.IPPROTO_TCP for protocol, _ in talk.ports):
                self.say(talk, network, f"A computer from a network that is new here connected to {app.title}: {network} ({place}).", True)
        if talk.seal and not talk.seal.safe and owner not in ("Private network", "Your router"):
            if talk.seal is seals.OPEN:
                self.say(talk, "open", f"{app.title} talks to {place} without encryption. Others on the way can read it.", False)
            else:
                self.say(talk, "weak", f"{app.title} uses {talk.seal.name} with {place}. {talk.seal.note}", True)

    def say(self, talk, kind, words, urgent):
        key = talk.app.key, talk.name if kind in ("open", "weak") else "", kind
        if key in self.told:
            return
        self.told.add(key)
        found = Finding(time.time(), talk.app, talk.name, plain(words, 400), urgent)
        self.findings.append(found)
        if urgent:
            self.waiting.append(found)

    def take(self):
        """What the user should be told now."""
        found, self.waiting = self.waiting, []
        return found

    def save(self):
        """Write down what is known. If that fails, everything is only new again next time."""
        if not self.changed and self.beats > LEARN + SAVE:
            return
        with contextlib.suppress(OSError):
            self.FILE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            draft = self.FILE.with_name(f"known-{secrets.token_hex(4)}.new")
            try:
                with open(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600), "w") as f:
                    json.dump({"key": self.key, "seconds": self.beats, "known": self.known}, f)
                os.replace(draft, self.FILE)
                self.changed = False
            finally:
                draft.unlink(missing_ok=True)

    def forget(self):
        """Begin to learn from the start."""
        self.key, self.beats, self.known, self.told = secrets.token_hex(16), 0, {}, set()
        self.done.clear()
        self.changed = False
        self.FILE.unlink(missing_ok=True)
