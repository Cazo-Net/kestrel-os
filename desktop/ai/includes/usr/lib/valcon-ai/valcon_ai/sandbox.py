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


def wrap(argv, work=None, cwd=None, show=None):
    """show is one file that the command must be able to see."""
    if cwd and not safe(cwd):
        cwd = None
    bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
    if not bwrap:
        raise OSError("bubblewrap is not installed, so commands cannot be isolated")
    args = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
            "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/run", "--tmpfs", "/tmp"]
    if cwd:  # /tmp and /run are hidden, so bring back the folder that the user is in
        args += ["--ro-bind", str(cwd), str(cwd)]
    if show:
        args += ["--ro-bind", str(show), str(show)]
    if work:
        args += ["--bind", str(work), str(work)]
    args += ["--chdir", str(cwd or work or "/"), "--clearenv", "--setenv", "PATH", PATH, "--setenv", "TERM", "dumb",
             "--setenv", "LC_ALL", "C.UTF-8", "--setenv", "HOME", str(Path.home()), "--setenv", "MANWIDTH", "90"]
    return [*args, "--", *argv]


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
