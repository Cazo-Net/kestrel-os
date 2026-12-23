"""Runs in a client's workspace and starts an X server for older programs, such as Burp Suite and ZAP, when the first one asks.

The server belongs to this workspace alone, and its windows go through the same shielded screen
connection as all others. It has no socket without a file: those don't stop at the workspace's
walls, and other accounts on this computer could connect.
"""
import os
import select
import socket
import subprocess
import time

SERVER = "/usr/lib/valcon-recon/xwayland-satellite"
NUMBER = ":77"      # the desktop's own servers have low numbers, and programs ask for a socket without a file first

os.makedirs("/tmp/.X11-unix", exist_ok=True)
with socket.socket(socket.AF_UNIX) as s:
    s.bind(f"/tmp/.X11-unix/X{NUMBER[1:]}")
    s.listen(64)
    if os.fork():
        os._exit(0)     # programs can start now
    while True:
        select.select([s], [], [])
        subprocess.run([SERVER, NUMBER, "-nolisten", "local", "-listenfd", str(s.fileno())], pass_fds=[s.fileno()], stdin=subprocess.DEVNULL)
        time.sleep(1)   # it ends by itself only after a crash
