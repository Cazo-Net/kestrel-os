"""The proxy that some companies want: one setting for every program.

Programs look in different places: KDE's and Chromium in kioslaverc, Firefox and GNOME's in gsettings, those in a terminal
in their environment, and the updates in apt's settings, which only root may change.
"""
import json
import os
import pathlib
import re
import socket

import system
from system import Cancelled, Failed, as_admin, run

GROUP = ("kioslaverc", "Proxy Settings")
NOT_FOR = "localhost", "127.0.0.1", "::1", ".local"
SCHEMA = "org.gnome.system.proxy"
NAMES = "http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY"
APT = pathlib.Path("/etc/apt/apt.conf.d/98valcon-proxy")


def environment():
    return pathlib.Path(os.environ.get("XDG_CONFIG_HOME") or pathlib.Path.home() / ".config") / "environment.d/60-valcon-proxy.conf"


def clean(typed):
    """"proxy.company.com:8080" from what somebody typed or copied."""
    found = re.fullmatch(r"(?:http://)?([A-Za-z0-9.-]+|\[[0-9A-Fa-f:]+\]):(\d{1,5})/?", typed.strip())
    if not found or not 0 < int(found[2]) < 65536:
        raise Failed("Type the proxy as name:number, for example proxy.company.com:8080. Its user name and password are asked for later.")
    return f"{found[1]}:{int(found[2])}"


def now():
    """(kind, address): "off", "address" with name:number, "file" with the address of a file that says it, or "other"."""
    kind = system.read(*GROUP, "ProxyType", default="0")
    if kind == "1":
        host, _, port = system.read(*GROUP, "httpProxy").removeprefix("http://").replace(" ", ":").rstrip("/").rpartition(":")
        return "address", f"{host}:{port}"
    if kind == "2":
        return "file", system.read(*GROUP, "Proxy Config Script")
    return ("off", "") if kind == "0" else ("other", "")


def answers(address, seconds=5):
    host, _, port = address.rpartition(":")
    try:
        socket.create_connection((host.strip("[]"), int(port)), seconds).close()
        return True
    except (OSError, ValueError):
        return False


def choose(kind, address=""):
    """Tell every program. Returns what the user should know, or ""."""
    if kind == "address":
        address = clean(address)
    elif kind == "file" and not re.fullmatch(r"https?://[^\s\"'\\]+", address := address.strip()):
        raise Failed("Type the address of the file, for example http://proxy.company.com/proxy.pac.")
    url, (host, _, port) = f"http://{address}", address.rpartition(":")
    # KDE's own programs, and Chromium
    if kind == "address":
        for key in ("httpProxy", "httpsProxy"):
            system.write(*GROUP, key, f"http://{host} {port}")
        system.write(*GROUP, "NoProxyFor", ",".join(NOT_FOR))
    elif kind == "file":
        system.write(*GROUP, "Proxy Config Script", address)
    system.write(*GROUP, "ProxyType", {"off": 0, "address": 1, "file": 2}[kind])
    run("busctl", "--user", "emit", "/KIO/Scheduler", "org.kde.KIO.Scheduler", "reparseSlaveConfiguration", "s", "", check=False)
    # Firefox, Thunderbird and apps from Flathub
    if kind == "address":
        for part in ("http", "https"):
            run("gsettings", "set", f"{SCHEMA}.{part}", "host", host.strip("[]"))
            run("gsettings", "set", f"{SCHEMA}.{part}", "port", port)
        run("gsettings", "set", SCHEMA, "ignore-hosts", json.dumps([*NOT_FOR[:3], "*.local"]).replace('"', "'"))
    elif kind == "file":
        run("gsettings", "set", SCHEMA, "autoconfig-url", address)
    run("gsettings", "set", SCHEMA, "mode", {"off": "none", "address": "manual", "file": "auto"}[kind])
    # What starts from a terminal, from the next login on. It can't read such a file.
    path = environment()
    if kind == "address":
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(f"{name}={url}\n" for name in NAMES) + "".join(f"{name}={','.join(NOT_FOR)}\n" for name in ("no_proxy", "NO_PROXY")))
    else:
        path.unlink(missing_ok=True)
    if kind != "address" and not APT.exists():
        return "Updates and programs in a terminal can't read such a file. They need the proxy's own address." if kind == "file" else ""
    try:
        as_admin("proxy", address if kind == "address" else "off")
    except Cancelled:
        return "Updates still go the old way, because the password was not given. Everything else follows."
    return ("Programs in a terminal follow after the next login, and Firefox in security mode when it is opened again. Turn the proxy off again in other networks." if kind == "address" else "")
