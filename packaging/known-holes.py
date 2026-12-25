#!/usr/bin/env python3
"""List the known security holes in a Valcon system for which a repair exists.

usage: known-holes.py SYSTEM HOLES

  SYSTEM   the folder with the system's files, such as the image's filesystem.squashfs, mounted
  HOLES    a folder for the lists of known holes from osv.dev. Missing lists are downloaded, about
           170 MB. Empty it to get new ones

It looks at every Debian package, and at the libraries inside programs that don't come from Debian: Go, Java,
Python and Ruby. It only compares versions, so someone has to judge whether Valcon uses the part with the hole.
It can't see libraries in Rust programs, nor files that lie beside an image, such as the assistant's model.
Needs python3-apt, curl and Go. It runs nothing from SYSTEM.
"""
import collections
import io
import json
import os
import pathlib
import re
import subprocess
import sys
import zipfile

import apt_pkg

ADDRESS = "https://osv-vulnerabilities.storage.googleapis.com/{}/all.zip"
TOOLS = pathlib.Path(__file__).resolve().parents[1] / "desktop/tools/tools.list"
RELEASE = 13    # of Debian
# Programs that Valcon builds from the source of Debian's next version, under a name of its own.
RENAMED = {"valcon-ai-runtime": ("llama.cpp", "1:")}
MAKERS = ("CAZO NET <", "Valcon OS <")     # of the packages that Valcon builds itself


def ours(package):
    """Did Valcon build this package? A tool has the name that its makers gave it, like Debian's own package of it, so the name can't tell."""
    return package["Package"].startswith("valcon-") or package.get("Maintainer", "").startswith(MAKERS)


def key(version):
    """For comparing versions of libraries: 1.2 is 1.2.0, and 1.2-rc1 comes before it. "0" is the start of everything."""
    if version == "0":
        return [], False, ""
    numbers, rest = re.match(r"v?([\d.]*)[-.]?([^+]*)", version).groups()
    numbers = [int(n) for n in numbers.split(".") if n]
    while numbers and not numbers[-1]:
        numbers.pop()
    final = not rest or re.match(r"final|ga|jre|post|java|release", rest, re.I)
    return numbers, bool(final), rest


def repair(version, affected):
    """The version that closes this hole, "" if there is none yet, or None if the hole isn't in this version."""
    here, found = key(version), "" if version in affected.get("versions", []) else None
    for one in affected.get("ranges", []):
        if one["type"] == "GIT":
            continue
        inside = False
        for when, kind, name in sorted((key(name), kind, name) for event in one["events"] for kind, name in event.items()):
            if when > here:
                if inside and kind == "fixed":
                    return name
            elif kind != "last_affected" or when < here:
                inside = kind == "introduced"
        found = "" if inside else found
    return found


def holes(folder, kind):
    """Each known hole as (its number, package, the entry about that package)."""
    file = folder / f"{kind}.zip"
    if not file.exists():
        part = file.with_suffix(".part")
        subprocess.run(["curl", "-fsSL", "--retry", "3", "-o", part, ADDRESS.format(kind)], check=True)
        part.rename(file)
    with zipfile.ZipFile(file) as lists:
        for name in lists.namelist():
            if name.startswith("MAL-"):    # malware under the name of a library, not a hole
                continue
            hole = json.loads(lists.read(name))
            if not hole.get("withdrawn"):
                for affected in hole.get("affected", []):
                    if "package" in affected:
                        yield hole["id"], affected


def show(title, found, open_):
    print(f"\n{title}: {len(found)} with a repair, {open_} known holes without one")
    for (name, version), fixes in sorted(found.items()):
        where = f" in {', '.join(sorted(fixes.where)[:4])}" if fixes.where else ""
        print(f"  {name} {version}{where}\n    {len(fixes.ids)} closed by {fixes.last}: {' '.join(sorted(fixes.ids, reverse=True)[:5])}")


class Fixes:
    def __init__(self, where=()):
        self.ids, self.last, self.where = set(), "", where

    def add(self, number, version, newer):
        self.ids.add(number)
        if not self.last or newer(version, self.last):
            self.last = version


def debian(system, folder):
    apt_pkg.init_system()
    newer = lambda one, other: apt_pkg.version_compare(one, other) > 0
    # Debian lists the holes of backports nowhere. They have the versions of Debian's next release, so look there.
    sources = collections.defaultdict(set)
    with open(system / "var/lib/dpkg/status", errors="replace") as status:
        for package in apt_pkg.TagFile(status):
            if not package["Status"].endswith(" installed"):
                continue
            name, version = package["Package"], package["Version"]
            if ours(package) and name not in RENAMED and "Source" not in package:
                continue     # Debian's list is about Debian's own package of that name. libraries() looks inside ours.
            if source := re.fullmatch(r"(\S+)(?: \((.+)\))?", package.get("Source", "")):
                name, version = source[1], source[2] or version
            if name in RENAMED:
                name, epoch = RENAMED[name]
                sources[name, f"Debian:{RELEASE + 1}"].add((version, epoch + version.partition("~valcon")[0]))
            elif "~bpo" in version:
                sources[name, f"Debian:{RELEASE + 1}"].add((version, version.partition("~bpo")[0]))
            else:
                sources[name, f"Debian:{RELEASE}"].add((version, version))
    found, open_ = collections.defaultdict(Fixes), 0
    for number, affected in holes(folder, "Debian"):
        about = affected["package"]
        for shown, version in sources.get((about["name"], about["ecosystem"]), ()):
            fixed = [event["fixed"] for one in affected.get("ranges", []) for event in one["events"] if "fixed" in event]
            if not fixed:
                open_ += 1
            elif newer(fixed[-1], version):
                found[about["name"], shown].add(number, fixed[-1], newer)
    show("Debian packages", found, open_)


def libraries(system):
    """What is inside the programs that don't come from Debian: {kind: {(library, version): files}}."""
    found = {kind: collections.defaultdict(set) for kind in ("Go", "Maven", "PyPI", "RubyGems")}
    theirs = set()
    with open(system / "var/lib/dpkg/status", errors="replace") as status:
        own = {package["Package"] for package in apt_pkg.TagFile(status) if ours(package)}
    for file in (system / "var/lib/dpkg/info").glob("*.list"):
        if file.name[:-5].partition(":")[0] not in own:
            theirs.update(file.read_text(errors="replace").splitlines())

    def java(data, where, depth=0):
        try:
            archive = zipfile.ZipFile(data)
        except (zipfile.BadZipFile, OSError):
            return
        for name in archive.namelist():
            if name.endswith("/pom.properties"):
                about = dict(line.strip().split("=", 1) for line in archive.read(name).decode(errors="replace").splitlines() if "=" in line)
                if {"groupId", "artifactId", "version"} <= about.keys():
                    found["Maven"][f"{about['groupId']}:{about['artifactId']}", about["version"]].add(where)
            elif name.endswith((".jar", ".zap")) and depth < 4:
                java(io.BytesIO(archive.read(name)), where, depth + 1)

    programs = []
    for top in ("usr", "opt"):
        for folder, folders, files in os.walk(system / top):
            inside = "/" + os.path.relpath(folder, system)
            for name in folders:
                if (match := re.fullmatch(r"(.+?)-(\d.*)\.dist-info", name)) and f"{inside}/{name}" not in theirs:
                    found["PyPI"][re.sub(r"[-_.]+", "-", match[1]).lower(), match[2]].add(inside)
            for name in files:
                path = os.path.join(folder, name)
                if f"{inside}/{name}" in theirs or os.path.islink(path):
                    continue
                if name.endswith((".jar", ".zap")):
                    java(path, name)
                elif folder.endswith("/specifications") and (match := re.fullmatch(r"(.+?)-(\d[^-]*)(-.*)?\.gemspec", name)):
                    found["RubyGems"][match[1], match[2]].add(inside.split("/vendor/")[0])
                elif os.access(path, os.X_OK) and os.path.isfile(path):
                    with open(path, "rb") as file:
                        if file.read(4) == b"\x7fELF":
                            programs.append(path)
    pinned = {line.split("|")[1]: line.split("|")[3] for line in TOOLS.read_text().splitlines() if line.count("|") == 7 and line[0] != "#"}
    out = subprocess.run(["go", "version", "-m", *programs], capture_output=True, text=True).stdout if programs else ""
    name = ""
    for line in out.splitlines():
        if not line.startswith("\t"):
            path, _, compiler = line.rpartition(": go")
            name = os.path.basename(path)
            found["Go"]["stdlib", compiler.split()[0]].add(name)
        elif (part := line.split("\t"))[1] in ("mod", "dep", "=>") and len(part) > 3:
            # A program that was built from its own folder doesn't know its version.
            version = pinned.get({"bhapi": "bloodhound"}.get(name, name), "") if part[3] == "(devel)" else part[3]
            if version:
                found["Go"][part[2], version].add(name)
    return found


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    system, folder = map(pathlib.Path, sys.argv[1:])
    folder.mkdir(parents=True, exist_ok=True)
    debian(system, folder)
    newer = lambda one, other: key(one) > key(other)
    for kind, parts in libraries(system).items():
        versions = collections.defaultdict(set)
        for name, version in parts:
            versions[name].add(version)
        found, open_ = {}, 0
        for number, affected in holes(folder, kind):
            name = affected["package"]["name"]
            for version in versions.get(name, ()):
                fixed = repair(version, affected)
                if fixed:
                    found.setdefault((name, version), Fixes(parts[name, version])).add(number, fixed, newer)
                elif fixed == "":
                    open_ += 1
        show(f"{kind} libraries ({len(parts)} looked at)", found, open_)


if __name__ == "__main__":
    main()
