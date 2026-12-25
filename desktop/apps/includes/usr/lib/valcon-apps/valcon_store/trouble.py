"""Says in plain words why something didn't work. The tools underneath write for people who know them."""
import re

from valcon_apps import ui

OFFLINE = "The internet can't be reached. Check the connection, and try again."
# What a message has in it, and what that means. The first that fits counts.
MEANS = [(re.compile(pattern, re.I), words) for pattern, words in (
    (r"no space left|not enough (free |disk )?space|enough free space|min-free-space", "The disk is full. Make some room, and try again."),
    (r"could not get lock|unable to (acquire|lock)|is another process using it", "Another program is installing something. Try again when it is done."),
    (r"gpg|signature|checksum|hash sum mismatch|corrupt", "What came from the internet isn't what its makers signed, so it was thrown away. Try again later."),
    (r"temporary failure resolving|could ?n[o']t (resolve|connect)|network is unreachable", OFFLINE),
    (r"While (downloading|fetching) https?://(?!dl\.flathub\.org|flathub\.org)(?:www\.)?([\w.-]+)", "The app's files come from {2}, which didn't send them. Try again later."),
    (r"failed to fetch|unable to fetch|connection (failed|refused|reset|timed out)|\[(5|6|7|18|28|35|52|55|56|92)\]|"
     r"timed? ?out|proxy failed", "The download broke off. Check the internet, and try again."),
    (r"no such ref", "Flathub doesn't have this app any more."),
    (r"no authentication agent", "The question for your password couldn't open. Sign out and in again, and then try once more."),
)]


def words(answer):
    """Words for the user, from a job's answer. A message that is not known is shown as it is."""
    if answer.get("offline"):
        return OFFLINE
    said = ui.plain(answer.get("error", ""), 400)
    for pattern, means in MEANS:
        if not answer.get("final") and (hit := pattern.search(said)):
            return ui.plain(means.format(*[hit[0], *hit.groups()]), 220)
    return ui.plain(said, 220)
