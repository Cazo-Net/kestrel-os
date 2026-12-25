#!/usr/bin/python3 -I
"""Behind the seal this is xdg-open. A web page opens in the user's own browser, and not in a second one in here that knows no
passwords. A manual on the program's own disk C: opens in here, because it could be made to harm."""
import os
import socket
import sys

DOOR = "/run/valcon/door"

if len(sys.argv) != 2:
    sys.exit("usage: xdg-open ADDRESS")
if sys.argv[1].startswith(("https://", "http://")):
    with socket.socket(socket.AF_UNIX) as door:
        door.settimeout(5)
        door.connect(DOOR)
        door.sendall(sys.argv[1].encode("utf-8", "replace")[:4000])
else:
    os.execv("/usr/bin/firefox", ["firefox", "--", sys.argv[1]])
