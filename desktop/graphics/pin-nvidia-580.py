#!/usr/bin/python3 -I
"""Write down the packages of NVIDIA's newest 580 driver, with their checksums.

    ./pin-nvidia-580.py > includes/usr/share/valcon-graphics/nvidia-580.list

NVIDIA has this driver, for the GTX 750 to the GTX 1080, only in its source for Debian 12. The key
of that source is signed with SHA-1, which Debian 13 refuses. So Valcon compares each package with
the checksum in this list instead. Run this again when NVIDIA fixes something in the driver, look
at what changed, and test it before you commit the list.
"""
import gzip
import re
import sys
import urllib.request

SITE = "https://developer.download.nvidia.com/compute/cuda/repos/debian12/x86_64/"
WANTED = {"amd64": ["nvidia-driver", "nvidia-driver-cuda", "nvidia-kernel-dkms"], "i386": ["nvidia-driver-libs"]}

with urllib.request.urlopen(SITE + "Packages.gz", timeout=60) as index:
    blocks = gzip.decompress(index.read()).decode().split("\n\n")
packages = [dict(re.findall(r"^([A-Z][\w-]*): (.*)$", block, re.M)) for block in blocks if block.strip()]
packages.sort(key=lambda p: [int(n) for n in re.findall(r"\d+", p["Version"] if ":" in p["Version"] else "0:" + p["Version"])])
newest = [p["Version"] for p in packages if p["Package"] == "nvidia-driver" and p["Version"].startswith("580.")][-1]
print(f"# NVIDIA's driver {newest}, from {SITE}\n# Written by pin-nvidia-580.py.")
shared = set()  # the 64-bit packages that also serve 32-bit programs, and refuse a 32-bit twin
for architecture, todo in WANTED.items():
    # Its parts for Wayland and X11 have versions of their own. Debian 13 has only some of them, and too old.
    here = {p["Package"]: p for p in packages if p["Architecture"] in (architecture, "all") and
            (p["Version"] == newest or p["Package"].startswith("libnvidia-egl-"))}
    needed = set()
    while todo:
        name = todo.pop()
        if name in needed | shared:
            continue
        needed.add(name)
        for group in here[name].get("Depends", "").split(","):
            # Of several choices, apt takes the first one that exists.
            todo += [choice for choice in re.findall(r"(?:^|\|)\s*([\w.+-]+)", group) if choice in here][:1]
    shared = {name for name in needed if here[name].get("Multi-Arch") == "foreign"}
    for name in sorted(needed):
        print(f"{here[name]['SHA256']}  {here[name]['Filename'].removeprefix('./')}")
    print(f"{architecture}: {len(needed)} packages, {sum(int(here[n]['Size']) for n in needed) // 10**6} MB", file=sys.stderr)
