"""Watches the folder that programs for Windows share with the user. What they leave there must not run outside the seal when the user opens it.

Linux tells when something appears or changes, so a program has no time to put a file right and wrong again. All of the folder is looked at
then: only open folders are used, so a program can't put a link in the way and have files changed elsewhere.
"""
import contextlib
import ctypes
import errno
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
        return ctypes.get_errno() == errno.ELOOP   # a link of /proc is on the way
    try:
        return pathlib.Path(os.readlink(f"/proc/self/fd/{file}")).is_relative_to(private)
    finally:
        os.close(file)


class Guard:
    """private is the folder with the programs' own files. found is called once when a program left something that would start outside.
    Nobody can tell which program it was, so that every one that shares the folder hears of it."""

    def __init__(self, folder, private, found):
        self.folder, self.private, self.found = os.path.realpath(folder), pathlib.Path(os.path.realpath(private)), found
        self.over, self.end = threading.Event(), os.eventfd(0, os.EFD_CLOEXEC)
        self.news = LIBC.inotify_init1(os.O_NONBLOCK | os.O_CLOEXEC)   # -1 if the user has too many: then it looks every two seconds
        self.alarm = self.private / "alarm"   # out of reach for the programs
        self.private.mkdir(parents=True, exist_ok=True)
        if self.news >= 0:
            LIBC.inotify_add_watch(self.news, os.fsencode(self.private), CHANGED)
        self.look()   # what was there before is not the fault of the program that starts now
        self.heard = self.alarms()
        self.thread = threading.Thread(target=self.watch, daemon=True)
        self.thread.start()

    def alarms(self):
        try:
            return self.alarm.stat().st_mtime_ns
        except OSError:
            return 0

    def watch(self):
        while not self.over.is_set():
            if self.news in select.select([self.end, *([self.news] if self.news >= 0 else [])], [], [], 2)[0]:
                os.read(self.news, 1 << 16)
            began = time.monotonic()
            try:
                self.look()
            except OSError:   # better to close a program than to look away
                self.alarm.touch()
            if self.found and self.alarms() != self.heard:
                self.found()
                self.found = None
            self.over.wait(min(2, 5 * (time.monotonic() - began)))   # a large folder must not keep the computer busy

    def look(self):
        """Put everything right, and tell all if something was a trap."""
        for _ in range(3):
            trap, whole = self.walk()
            if trap:
                self.alarm.touch()
            if whole:
                return
        self.alarm.touch()   # somebody keeps moving folders away while they are looked at

    def walk(self):
        """Look into all folders: whether there was a trap, and False if a folder was moved meanwhile. Only one is open at a time, because a
        program can nest more of them than there may be open files. The way back is checked, so that it never leads elsewhere."""
        at, place, above, trap = os.open(self.folder, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC), self.folder, [], False
        try:
            found, folders = self.files(at, place)
            trap |= found
            while True:
                here = os.fstat(at)
                if folders:
                    name = folders.pop()
                    if len(os.fsencode(place)) + len(os.fsencode(name)) > 4096:   # Linux itself can't open what lies this deep
                        continue
                    try:
                        inner = os.open(name, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=at)
                    except OSError as error:   # gone already, or closed for the user as well
                        if error.errno in (errno.EMFILE, errno.ENFILE):
                            raise
                        continue
                    above.append(((here.st_dev, here.st_ino), place, folders))
                    os.close(at)
                    at, place = inner, os.path.join(place, name)
                    found, folders = self.files(at, place)
                    trap |= found
                elif above:
                    outer = os.open("..", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC, dir_fd=at)
                    os.close(at)
                    at, (known, place, folders) = outer, above.pop()
                    here = os.fstat(at)
                    if (here.st_dev, here.st_ino) != known:
                        return trap, False
                else:
                    return trap, True
        finally:
            os.close(at)

    def files(self, at, place):
        """Put the files of one folder right: whether there was a trap, and the folders in it."""
        trap, folders = False, []
        if self.news >= 0:
            LIBC.inotify_add_watch(self.news, os.fsencode(f"/proc/self/fd/{at}"), CHANGED)
        with os.scandir(at) as entries:
            entries = list(entries)
        for entry in entries:
            try:
                if entry.is_symlink():
                    if leads_out(entry.name, at, place, self.private):
                        os.unlink(entry.name, dir_fd=at)
                        trap = True
                elif entry.is_dir(follow_symlinks=False):
                    folders.append(entry.name)
                elif entry.is_file(follow_symlinks=False) and entry.stat(follow_symlinks=False).st_mode & 0o111:
                    trap |= self.not_executable(entry.name, at)
            except OSError as error:   # gone already, or something else by now
                if error.errno in (errno.EMFILE, errno.ENFILE):
                    raise
        return trap, folders

    @staticmethod
    def not_executable(name, at):
        file = os.open(name, os.O_PATH | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=at)   # works without the right to read it, too
        try:
            if not stat.S_ISREG(mode := os.fstat(file).st_mode):
                return False
            os.chmod(f"/proc/self/fd/{file}", stat.S_IMODE(mode) & ~0o111)
            with open(f"/proc/self/fd/{file}", "rb") as data:
                return STARTER in data.read(1 << 16)
        finally:
            os.close(file)

    def close(self):
        """After the seal is gone."""
        self.over.set()
        os.eventfd_write(self.end, 1)
        self.thread.join()
        with contextlib.suppress(OSError):
            self.look()
        for file in (self.end, *([self.news] if self.news >= 0 else [])):
            os.close(file)
