"""Run the part of an app that handles untrusted data where it can reach nothing else.

The program sees /usr read-only, an empty home and what it is given on standard input. It
has no desktop, D-Bus or user files, and no network unless the caller asks for it.
"""
import shutil

ETC = ("resolv.conf", "hosts", "nsswitch.conf", "services", "protocols", "alternatives")


def wrap(argv, network=False, show=(), room=0, files=None, work=None):
    """Return the command that runs argv in the sandbox, with the folders in show read-only. room: the most bytes that it may write.
    files: what else it may read, as {its path in there: the number of the open file}. work: the number of an open folder, where it starts
    and may write; when the command has ended, nothing that it started is left to write there. Hand these numbers on with pass_fds. An open
    file stays the same one, whoever else can change the folder it lies in.
    Raises OSError without bubblewrap. Start it with an empty environment: the first process inside keeps that of bubblewrap."""
    bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
    if not bwrap:
        raise OSError("bubblewrap is not installed, so this cannot be done safely")
    # bubblewrap stays visible inside as process 1, so it starts without the user's environment too.
    args = ["/usr/bin/env", "-i", bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--dev", "/dev", "--proc", "/proc", *(["--size", str(room)] if room else []), "--tmpfs", "/tmp"]
    for link in ("bin", "sbin", "lib", "lib64"):
        args += ["--symlink", f"usr/{link}", f"/{link}"]
    if network:
        args += ["--share-net"]
        for name in ETC:
            args += ["--ro-bind-try", f"/etc/{name}", f"/etc/{name}"]
    for folder in show:
        args += ["--ro-bind", str(folder), str(folder)]
    for path, number in (files or {}).items():
        args += ["--ro-bind-fd", str(number), path]
    if work is not None:
        args += ["--bind-fd", str(work), "/work", "--as-pid-1"]   # without a first process of bubblewrap's own, whose end would not wait for the others
    for name, value in (("PATH", "/usr/bin:/bin:/usr/sbin:/sbin"), ("HOME", "/tmp"), ("LC_ALL", "C.UTF-8")):
        args += ["--setenv", name, value]
    return [*args, "--chdir", "/tmp" if work is None else "/work", "--", *argv]
