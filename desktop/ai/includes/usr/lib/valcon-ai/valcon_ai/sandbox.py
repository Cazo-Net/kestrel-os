"""Run local commands where they can look but not touch.

A command here has no network, sees the disk read-only and may write only to one work
folder. It cannot reach the desktop, the system bus or sudo, so an approved command
cannot get around the approved targets or change the system.
"""
import os
import shutil
import signal
import subprocess
from pathlib import Path

PATH = "/usr/local/bin:/usr/bin:/bin:/usr/local/sbin:/usr/sbin:/sbin"


HIDDEN = ("/run", "/tmp", "/proc", "/dev")


def safe(folder):
    """Whether a folder can be shown without also showing what the sandbox hides, such as the sockets under /run."""
    folder = Path(folder).resolve()
    return not (folder == Path("/run") or folder.is_relative_to("/run")
                or any(Path(h).is_relative_to(folder) for h in HIDDEN))


def closed(path, hide, keep=None):
    """Whether a path is inside one of the hidden folders, and not inside the one folder kept open."""
    path = Path(path).resolve()
    if keep and path.is_relative_to(Path(keep).resolve()):
        return False
    return any(path.is_relative_to(Path(h).resolve()) for h in hide)


def wrap(argv, work=None, cwd=None, show=None, hide=(), keep=None):
    """show is one file that the command must be able to see. The folders in hide are empty for the
    command, except for keep: that is how one client's chat cannot read another client's files."""
    if cwd and (not safe(cwd) or closed(cwd, hide, keep)):
        cwd = None
    bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
    if not bwrap:
        raise OSError("bubblewrap is not installed, so commands cannot be isolated")
    # bubblewrap stays visible inside as process 1, so it starts without the user's environment too.
    args = ["/usr/bin/env", "-i", bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
            "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/run", "--tmpfs", "/tmp"]
    if cwd:  # /tmp and /run are hidden, so bring back the folder that the user is in
        args += ["--ro-bind", str(cwd), str(cwd)]
    if show:
        args += ["--ro-bind", str(show), str(show)]
    for folder in hide:   # after the folders above, or the user's home would bring them back
        if Path(folder).is_dir():
            args += ["--tmpfs", str(Path(folder).resolve())]
    if keep:
        args += ["--ro-bind", str(keep), str(keep)]
    if work:
        args += ["--bind", str(work), str(work)]
    args += ["--chdir", str(cwd or work or "/"), "--clearenv", "--setenv", "PATH", PATH, "--setenv", "TERM", "dumb",
             "--setenv", "LC_ALL", "C.UTF-8", "--setenv", "HOME", str(Path.home()), "--setenv", "MANWIDTH", "90"]
    return [*args, "--", *argv]


def with_hosts(argv, hosts=None, empty=None):
    """Run a command as it is, but with another /etc/hosts, or with a folder that seems empty."""
    bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
    if not bwrap:
        raise OSError("bubblewrap is not installed, so the scan cannot be held to the checked addresses")
    return [bwrap, "--die-with-parent", "--dev-bind", "/", "/", *(["--ro-bind", str(hosts), os.path.realpath("/etc/hosts")] if hosts else []),
            *(["--tmpfs", str(empty)] if empty else []), "--", *argv]


def stop(p):
    """End a process group that was started with start_new_session."""
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            os.killpg(p.pid, sig)
            p.wait(5)
            return
        except ProcessLookupError:
            p.wait()
            return
        except subprocess.TimeoutExpired:
            continue


def read(argv, timeout=30, limit=2_000_000, show=None):
    """Run a read-only command in the sandbox and return its text. show is a path that must be visible."""
    p = subprocess.Popen(wrap(argv, show=show), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, start_new_session=True)
    try:
        out, _ = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        stop(p)
        return "(took too long)"
    return out[:limit].decode(errors="replace")
