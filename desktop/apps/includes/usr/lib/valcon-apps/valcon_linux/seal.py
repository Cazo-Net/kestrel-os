"""The seal around a downloaded AppImage. It sees itself, a home folder of its own and the folder "Apps" in the user's home.

The parts that keep it in are those of the programs for Windows: the filters for the kernel, and Landlock for sockets without a file.
What it shares with the rest is said in the README: the screen's X server, the sound and the network.
"""
import os
import pathlib
import shutil

from valcon_windows.seal import ETC, screen_key, start  # noqa: F401, start is used through this module

HOME = "/home/user"   # inside, for everyone: the user's own name is none of a program's business
SHARED = f"{HOME}/Apps"
APP = "/app"
TMP = "/tmp"
DOOR = "/run/valcon/door"
INSIDE = "/usr/lib/valcon-apps/valcon_linux/inside.py"


def command(app, argv, home=None, tmp=None, shared=None, door=None, writable=False):
    """The command that runs argv behind the seal.

    app is the folder with the unpacked program, which the program itself can't change. With a home it is shown on the screen, and
    without one it only gets a bare room to be unpacked in. What it writes to the door is a wish to open a web page.
    """
    bwrap = shutil.which("bwrap", path="/usr/bin:/bin")
    if not bwrap:
        raise OSError("bubblewrap is not installed, so this can't be done safely")
    args = [bwrap, "--unshare-user", "--unshare-all", "--disable-userns", "--die-with-parent", "--new-session", "--cap-drop", "ALL", "--clearenv",
            "--ro-bind", "/usr", "/usr", "--proc", "/proc", "--dev", "/dev", "--bind" if writable else "--ro-bind", str(app), APP]
    args += ["--bind", str(tmp), TMP] if tmp else ["--tmpfs", TMP]
    for link in ("bin", "sbin", "lib", "lib64"):
        args += ["--symlink", f"usr/{link}", f"/{link}"]
    for name in ETC:
        args += ["--ro-bind-try", f"/etc/{name}", f"/etc/{name}"]
    environment = {"HOME": HOME, "USER": "user", "LOGNAME": "user", "PATH": "/usr/bin:/bin", "LANG": os.environ.get("LANG", "C.UTF-8"), "XDG_RUNTIME_DIR": "/run/user"}
    if not home:
        args += ["--dir", HOME, "--dir", "/run/user"]
    else:
        # Browsers inside programs make a sandbox of their own, which can't be made in here. This seal takes its place.
        environment |= {"APPDIR": f"{APP}/squashfs-root", "ELECTRON_DISABLE_SANDBOX": "1", "QTWEBENGINE_DISABLE_SANDBOX": "1", "XDG_SESSION_TYPE": "x11"}
        args += ["--bind", str(home), HOME, "--bind", str(shared), SHARED, "--perms", "0700", "--tmpfs", "/run/user", "--share-net"]
        if door:
            # A web page opens in the user's own browser, and not in a second one in here that knows no passwords.
            args += ["--ro-bind", str(door), DOOR, "--ro-bind-try", INSIDE, "/usr/bin/xdg-open"]
            environment["BROWSER"] = "/usr/bin/xdg-open"
        for device in ("dri", "nvidiactl", "nvidia-modeset", *(f"nvidia{n}" for n in range(4))):
            args += ["--dev-bind-try", f"/dev/{device}", f"/dev/{device}"]
        for part in ("bus", "class", "dev", "devices"):  # where graphics drivers look up the card
            args += ["--ro-bind-try", f"/sys/{part}", f"/sys/{part}"]
        args += ["--ro-bind-try", "/proc/driver/nvidia", "/proc/driver/nvidia"]
        number = os.environ.get("DISPLAY", ":0").partition(":")[2].partition(".")[0]
        args += ["--ro-bind-try", f"/tmp/.X11-unix/X{number}", f"/tmp/.X11-unix/X{number}"]
        environment["DISPLAY"] = f"unix:/tmp/.X11-unix/X{number}"   # by its path, see valcon_windows/seal.py
        if key := screen_key():
            args += ["--ro-bind", key, "/run/valcon/screen-key"]
            environment["XAUTHORITY"] = "/run/valcon/screen-key"
        sound = f"{os.environ.get('XDG_RUNTIME_DIR', '/nowhere')}/pulse/native"
        if os.path.exists(sound):
            args += ["--ro-bind", sound, "/run/valcon/sound"]
            environment["PULSE_SERVER"] = "unix:/run/valcon/sound"
    for name, value in environment.items():
        args += ["--setenv", name, value]
    return [*args, "--chdir", APP if writable else HOME, "--", *argv]


def folder(path):
    path = pathlib.Path(path)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    return path
