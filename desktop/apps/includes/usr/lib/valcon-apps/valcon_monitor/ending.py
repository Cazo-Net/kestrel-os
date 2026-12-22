"""Ends programs. A process is given by its number and the time it started, so that a new one with the same number is safe."""
import os
import signal

from .model import small_file


def alive(pid, started):
    try:
        text = small_file(f"/proc/{pid}/stat")
    except OSError:
        return False
    rest = text[text.rindex(")") + 2:].split()
    return int(rest[19]) == started and rest[0] not in "ZX"


def send(targets, number=signal.SIGTERM):
    """Send a signal to processes, given as (number, start time). Returns how many refused it, because they belong to another user."""
    refused = 0
    for pid, started in targets:
        try:
            fd = os.pidfd_open(pid)   # holds on to this process
        except OSError:
            continue
        try:
            if alive(pid, started):
                signal.pidfd_send_signal(fd, number)
        except ProcessLookupError:
            pass
        except OSError:
            refused += 1
        finally:
            os.close(fd)
    return refused
