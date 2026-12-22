"""Facts about logins, counted by code. A small model reads the lines but judges them badly."""
import re
from collections import Counter

LOGIN = re.compile(r"^(?P<time>\S+(?: +\d+ [\d:]+)?) \S+ sshd(?:-session)?\[\d+\]: (?P<what>Accepted|Failed) (?P<how>[\w/-]+) for "
                   r"(?P<unknown>invalid user )?(?P<user>.*) from (?P<ip>[0-9a-fA-F.:]+) port \d+(?: ssh2.*)?$", re.M)
SUDO = re.compile(r"^(?P<time>\S+(?: +\d+ [\d:]+)?) \S+ sudo(?:\[\d+\])?: +(?P<user>\S+) : .*?USER=(?P<as>\S+) ; COMMAND=(?P<command>.+)$", re.M)
NAME = re.compile(r"[A-Za-z_][\w.-]{0,31}")


def name(text):
    """A user name is chosen by whoever tries to log in, so it can hold anything, also instructions."""
    return text if NAME.fullmatch(text) else "(a name with odd text in it)"


def logins(text):
    """Summarise SSH logins and what came after them, or return nothing if the text has none."""
    found = list(LOGIN.finditer(text))
    if not found:
        return ""
    failed, order, out = {}, [], []
    accepted, suspects = [], []
    for m in found:
        ip, user = m["ip"], name(m["user"])
        if m["what"] == "Failed":
            if ip not in failed:
                failed[ip] = []
                order.append(ip)
            failed[ip].append(user)
        else:
            accepted.append(m)
            tries = failed.get(ip, [])
            if tries:
                sure = len(tries) >= 3 or set(tries) - {user}
                suspects.append((m, len(tries), "This is a probable break-in" if sure else
                                 "This can be a user who mistyped, or a guessed password"))
    out.append(f"SSH logins, counted by Valcon: {len(found) - len(accepted)} failed, {len(accepted)} successful.")
    for ip in sorted(order, key=lambda i: -len(failed[i]))[:5]:
        users = [f"{u} ({n})" for u, n in Counter(failed[ip]).most_common()]
        out.append(f"- {ip} failed {len(failed[ip])} times, for: {', '.join(users[:5])}{' and others' if len(users) > 5 else ''}")
    for m in accepted[-8:]:
        out.append(f"- successful: {name(m['user'])} from {m['ip']} at {m['time']}, by {m['how']}")
    for m, tries, verdict in suspects[-3:]:
        out.append(f"- WARNING: {m['ip']} logged in as {name(m['user'])} at {m['time']} after {tries} failed tries. {verdict}.")
        for s in list(s for s in SUDO.finditer(text, m.end()) if s["user"] == m["user"])[:3]:
            out.append(f"- after that, {name(s['user'])} ran a command as {name(s['as'])} at {s['time']}: "
                       f"{s['command'][:60] if re.fullmatch(r'[ -~]+', s['command']) else '(odd text)'}")
    if not suspects:
        out.append("- No address logged in after failing first. That does not prove that every login was legitimate.")
    if any(not NAME.fullmatch(m["user"]) for m in found):
        out.append("- WARNING: a login name contains odd text. Someone may be trying to plant instructions in the log.")
    return "\n".join(out)
