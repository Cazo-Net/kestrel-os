"""Watches the folder that programs for Windows share with the user. What they leave there must not run outside the seal when the user opens it.

Linux tells when something appears or changes, so a program has no time to put a file right and wrong again. All of the folder is looked at
then: only open folders are used, so a program can't put a link in the way and have files changed elsewhere.
"""
import ctypes
import os
import pathlib
import select
import stat
import struct
import threading
import time

LIBC = ctypes.CDLL(None, use_errno=True)
CHANGED = 0x4 | 0x80 | 0x100   # rights, moved here, new
OPENAT2, NO_MAGIC_LINKS = 437, 2
STARTER = b"[Desktop Entry]"   # a file of Linux that starts something


def leads_out(name, at, place, private):
    """True for a link to what is kept for programs alone, or through /proc, where their folders can be seen as well."""
    aim = os.path.realpath(os.path.join(place, name))
    if aim.startswith("/proc/") or pathlib.Path(aim).is_relative_to(private):
        return True
    how = struct.pack("QQQ", os.O_PATH | os.O_CLOEXEC, 0, NO_MAGIC_LINKS)
    if (file := LIBC.syscall(OPENAT2, at, os.fsencode(name), how, len(how))) < 0:
        return ctypes.get_errno() == 40   # ELOOP: a link of /proc is on the way
    try:
        return pathlib.Path(os.readlink(f"/proc/self/fd/{file}")).is_relative_to(private)
    finally:
        os.close(file)


class Guard:
    """private is the folder with the programs' own files. found is called when a program left something that would start outside."""

    def __init__(self, folder, private, found):
        self.folder, self.private, self.found = os.path.realpath(folder), pathlib.Path(os.path.realpath(private)), found
        self.over, self.end = threading.Event(), os.eventfd(0, os.EFD_CLOEXEC)
        self.news = LIBC.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)   # -1 if the user has too many: then it looks every two seconds
        self.look()   # what was there before is nobody's fault
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()

    def watch(self):
        while not self.over.is_set():
            if self.news in select.select([self.end, *([self.news] if self.news >= 0 else [])], [], [], 2)[0]:
                os.read(self.news, 1 << 16)
            began = time.monotonic()
            if self.look():
                self.found()
            self.over.wait(5 * (time.monotonic() - began))   # a large folder must not keep the computer busy

    def look(self):
        """Put everything right. True if something was a trap."""
        trap = False
        for place, folders, files, at in os.fwalk(self.folder):
            if self.news >= 0:
                LIBC.inotify_add_watch(self.news, os.fsencode(f"/proc/self/fd/{at}"), CHANGED)
            for name in [*folders, *files]:
                try:
                    mode = os.stat(name, dir_fd=at, follow_symlinks=False).st_mode
                    if stat.S_ISLNK(mode) and leads_out(name, at, place, self.private):
                        os.unlink(name, dir_fd=at)
                        trap = True
                    elif stat.S_ISREG(mode) and mode & 0o111:
                        trap |= self.not_executable(name, at)
                except OSError:   # gone already
                    continue
        return trap

    @staticmethod
    def not_executable(name, at):
        file = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC, dir_fd=at)
        try:
            if not stat.S_ISREG(mode := os.fstat(file).st_mode):
                return False
            os.fchmod(file, stat.S_IMODE(mode) & ~0o111)
            return STARTER in os.pread(file, 1 << 16, 0)
        finally:
            os.close(file)

    def __enter__(self):
        return self

    def __exit__(self, *_error):
        self.close()

    def close(self):
        """When the seal is gone."""
        self.over.set()
        os.eventfd_write(self.end, 1)
        self.thread.join()
        self.look()
        for file in (self.end, *([self.news] if self.news >= 0 else [])):
            os.close(file)
