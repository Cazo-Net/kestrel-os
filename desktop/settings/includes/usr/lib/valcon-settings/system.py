"""Talk to the system: run commands, call D-Bus services, read and write Plasma's settings.

Nothing here keeps a copy of a setting. Every page reads the system's own value and writes
it back in the place where Plasma, NetworkManager and the others keep it.
"""
import importlib.util
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

HELPER = "/usr/lib/valcon-settings/admin"


def later(name):
    """A module that is read when something in it is first used. For large ones: the window opens without waiting for them."""
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.find_spec(name)
    if spec is None:
        raise ModuleNotFoundError(f"No module named {name!r}", name=name)
    spec.loader = importlib.util.LazyLoader(spec.loader)
    module = sys.modules[name] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Failed(Exception):
    """A command failed. The text is shown to the user."""


class NoAnswer(Failed):
    """A program that ran for too long."""


class Cancelled(Failed):
    """The user closed the password prompt."""


def run(*command, check=True, give=None, timeout=60):
    """Run a command and return what it prints. LC_ALL=C keeps the output readable for us."""
    command = [str(part) for part in command]
    try:
        done = subprocess.run(command, capture_output=True, text=True, errors="replace", input=give, timeout=timeout,
                              stdin=subprocess.DEVNULL if give is None else None, env={**os.environ, "LC_ALL": "C.UTF-8"})
    except FileNotFoundError:
        raise Failed(f"{command[0]} is not installed.") from None
    except subprocess.TimeoutExpired:
        raise NoAnswer(f"{command[0]} did not answer in time.") from None
    if check and done.returncode:
        said = (done.stderr.strip() or done.stdout.strip()).splitlines()
        if said and said[-1] == "Error: NetworkManager is not running.":
            raise Failed("The network service is not running. “Fix it” on the page Internet starts it again.")
        raise Failed(said[-1].removeprefix("Error: ") if said else f"{command[0]} failed.")
    return done.stdout.rstrip("\n")


def has(command):
    return shutil.which(command) is not None


def open_app(*command):
    """Start another program and leave it running when Settings closes."""
    try:
        subprocess.Popen([str(part) for part in command], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)
    except FileNotFoundError:
        raise Failed(f"{command[0]} is not installed.") from None


def as_admin(*command):
    """Run one of our own few commands as root. Polkit asks for the owner's password."""
    return as_root(HELPER, *command)


def as_root(*command):
    """Run a Valcon program that has its own polkit rule."""
    done = subprocess.run(["pkexec", *map(str, command)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if done.returncode in (126, 127):
        raise Cancelled("The password was not given, so nothing changed.")
    if done.returncode:
        said = (done.stderr.strip() or done.stdout.strip()).splitlines()
        raise Failed(said[-1] if said else "That change did not work.")
    return done.stdout.rstrip("\n")


def owner_agrees():
    """Ask for the owner's password before a change that makes the computer less safe."""
    done = subprocess.run(["pkcheck", "--action-id", "com.cazonet.valcon.settings.weaken", "--process", str(os.getpid()),
                           "--allow-user-interaction"], capture_output=True, text=True)
    if done.returncode:
        raise Cancelled("The password was not given, so nothing changed.")


# D-Bus, through busctl

def _value(data):
    if isinstance(data, dict) and set(data) == {"type", "data"}:
        return _value(data["data"])
    if isinstance(data, dict):
        return {key: _value(value) for key, value in data.items()}
    if isinstance(data, list):
        return [_value(value) for value in data]
    return data


def call(service, path, interface, method, *args, system=False):
    """Call a method. args are a signature and its values, as busctl takes them."""
    out = run("busctl", "--system" if system else "--user", "--json=short", "call", service, path, interface, method, *args)
    data = _value(json.loads(out)) if out else []
    return data[0] if isinstance(data, list) and len(data) == 1 else data


def get(service, path, interface, *names, system=False):
    """Read properties. One name returns its value, several return a list."""
    out = run("busctl", "--system" if system else "--user", "--json=short", "get-property", service, path, interface, *names)
    values = [_value(json.loads(line)) for line in out.splitlines()]
    return values[0] if len(names) == 1 else values


def get_all(service, path, interface, system=False):
    return call(service, path, "org.freedesktop.DBus.Properties", "GetAll", "s", interface, system=system)


def put(service, path, interface, name, signature, *values, system=False):
    values = [str(value).lower() if isinstance(value, bool) else value for value in values]
    run("busctl", "--system" if system else "--user", "set-property", service, path, interface, name, signature, *values)


# Plasma's settings files

def _where(where):
    file, *groups, key = where
    parts = ["--file", file]
    for group in groups:
        parts += ["--group", group]
    return [*parts, "--key", key]


def _keys(path):
    """{(groups, key): value} of one of KDE's settings files."""
    try:
        lines = pathlib.Path(path).read_text(errors="replace").splitlines()
    except OSError:
        return {}
    found, group = {}, ()
    for line in lines:
        line = line.strip()
        if line.startswith("["):
            group = tuple(re.sub(r"\[\$\w+\]$", "", line)[1:-1].split("]["))
        elif "=" in line and not line.startswith("#"):
            key, value = line.split("=", 1)
            name, *marks = key.strip().split("[$")
            if "[" in name:
                continue   # a translation
            deleted = any("d" in mark for mark in marks)
            found[group, name.strip()] = None if deleted else re.sub(
                r"\\(.)", lambda m: {"s": " ", "t": "\t", "n": "\n", "r": "\r"}.get(m[1], m[1] if m[1] == "\\" else m[0]), value.strip())
    return found


def read(*where, default=""):
    """read(file, group..., key): the user's value, or the system-wide one.

    Reads the files itself, in KDE's order, because kreadconfig6 starts a program for every key.
    """
    file, *groups, key = where
    home = os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config"
    folders = [home, *(os.environ.get("XDG_CONFIG_DIRS") or "/etc/xdg").split(":")]
    for folder in folders:   # joining an absolute path gives that path
        known = _keys(pathlib.Path(folder) / file)
        if (tuple(groups), key) in known:
            value = known[tuple(groups), key]
            return default if value is None else value
    return default


def read_bool(*where, default=False):
    return read(*where, default="true" if default else "false").lower() == "true"


def read_int(*where, default=0):
    try:
        return int(float(read(*where, default=str(default))))
    except ValueError:
        return default


def write(*where_and_value):
    """write(file, group..., key, value). Running programs that watch the file follow at once."""
    *where, value = where_and_value
    kind = ["--type", "bool"] if isinstance(value, bool) else []
    text = str(value).lower() if isinstance(value, bool) else str(value)
    if shutil.disk_usage(pathlib.Path.home()).free < 1 << 20:   # kwriteconfig6 reports success on a full disk too
        raise Failed("The disk is full, so that was not saved. Make room, for example by emptying the trash, then try again.")
    run("kwriteconfig6", "--notify", *_where(where), *kind, "--", text)


def set_effect(name, on):
    """Turn an effect of KWin on or off, now and from now on."""
    write("kwinrc", "Plugins", f"{name}Enabled", on)
    # KWin reads the file when it starts, and changes a running effect only when asked.
    run("qdbus6", "org.kde.KWin", "/Effects", f"org.kde.kwin.Effects.{'loadEffect' if on else 'unloadEffect'}", name)


def kde_changed(kind, detail=0):
    """Tell running KDE applications that a global setting changed: 1 is fonts, 3 the general settings, 5 the pointer."""
    run("busctl", "--user", "emit", "/KGlobalSettings", "org.kde.KGlobalSettings", "notifyChange", "ii", kind, detail)


# KDE's own settings pages

DRAWN = {"flatpak-discover": "apps", "preferences-kde-connect": "device-mobile", "system-file-manager": "folder"}   # their own icons are no line drawings


def modules():
    """Every KDE settings page that is installed, as {id: (title, note, search words, icon)}."""
    found = {}
    # A few files belong to pages that kcmshell6 can't open on their own.
    plugins = {path.stem for path in pathlib.Path("/usr/lib").glob("*/qt6/plugins/plasma/kcms/*/*.so")}
    for path in sorted(pathlib.Path("/usr/share/applications").glob("kcm*.desktop")):
        if path.stem == "kcm_landingpage" or path.stem not in plugins:
            continue
        # Python's own reader needs ten times as long, mostly for translations.
        group = path.read_text(errors="replace").partition("[Desktop Entry]\n")[2].partition("\n[")[0]
        entry = dict(line.split("=", 1) for line in group.splitlines() if "=" in line and "[" not in line.split("=", 1)[0])
        icon = entry.get("Icon", "configure")
        found[path.stem] = (entry.get("Name", path.stem), entry.get("Comment", ""),
                            " ".join((entry.get("X-KDE-Keywords", ""), entry.get("Keywords", ""))), DRAWN.get(icon, icon))
    return found


def open_module(name, *args):
    open_app("kcmshell6", name, *args)
