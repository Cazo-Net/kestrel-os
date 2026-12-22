"""Run the part of an app that handles untrusted data where it can reach nothing else.

The program sees /usr read-only, an empty home and what it is given on standard input. It
has no desktop, D-Bus or user files, and no network unless the caller asks for it.
"""
import shutil

ETC = ("resolv.conf", "hosts", "nsswitch.conf", "services", "protocols", "alternatives")


def wrap(argv, network=False):
    """Return the command that runs argv in the sandbox. Raises OSError without bubblewrap."""
    bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
    if not bwrap:
        raise OSError("bubblewrap is not installed, so this cannot be done safely")
    args = [bwrap, "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp"]
    for link in ("bin", "sbin", "lib", "lib64"):
        args += ["--symlink", f"usr/{link}", f"/{link}"]
    if network:
        args += ["--share-net"]
        for name in ETC:
            args += ["--ro-bind-try", f"/etc/{name}", f"/etc/{name}"]
    for name, value in (("PATH", "/usr/bin:/bin:/usr/sbin:/sbin"), ("HOME", "/tmp"), ("LC_ALL", "C.UTF-8")):
        args += ["--setenv", name, value]
    return [*args, "--chdir", "/tmp", "--", *argv]
