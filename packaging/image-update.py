#!/usr/bin/env python3
"""What an update has to bring from one image of Valcon to the next, taken from the images themselves.

    image-update.py list ROOT > images/VERSION.list      write down what an image has that no Debian package brings
    image-update.py diff ROOT                            say what changed since the images in images/
    image-update.py tree ROOT FOLDER [PACKAGES]          collect it in FOLDER, for the package valcon-system. Beside it,
                                                         FOLDER.needs names the packages of Debian that were added, and
                                                         FOLDER.built those of KDE that Valcon builds and that changed

ROOT is the mounted filesystem.squashfs of an image. The same commit gives the same image, so what differs between two
images is what changed in Valcon, no matter which part of the build made it: a file of an app, a drawn picture, a compiled
program, a setting in /etc or a file of Debian's that a hook changed.

images/ has one list for the release that people installed (the oldest one) and one for each update since. A file that an update
brought once stays in the next ones: dpkg deletes a file that is missing from the next version of its package.

It stops at a change that an update can't carry. A step in valcon-system.postinst with the line that the stop asks for says that it is taken care of there.
PACKAGES is the folder with the packages of this update. It stops if one of Valcon's own packages is missing there.
"""
import hashlib
import os
import pathlib
import re
import shutil
import stat
import sys

IMAGES = pathlib.Path(__file__).resolve().parent / "images"
FILES = "/usr/share/valcon-system"
OWN = "valcon-system", "valcon-cli", "valcon-archive-keyring"     # built together with this list, see build-packages.sh
FOLDERS = "usr", "etc", "opt", "srv", "boot", "root", "home", "var"
# Made on each computer, by dpkg's triggers, by the first start or by valcon-system.postinst.
IGNORED = re.compile(r"""
    /(boot/(initrd|vmlinuz|config|System|grub/grubenv).*
    | var/(lib|cache|log|tmp|backups|spool|mail|crash)/.*
    | usr/lib/(modules|udev/hwdb\.bin|locale/locale-archive|x86_64-linux-gnu/(gio/modules/giomodule\.cache|gdk-pixbuf.*/loaders\.cache|gtk.*/immodules\.cache)).*
    | usr/share/(mime/(?!packages/).*|icons/[^/]*/icon-theme\.cache|applications/mimeinfo\.cache|glib-2\.0/schemas/gschemas\.compiled|man/.*|info/dir.*|doc/.*)
    | usr/share/(perl|python|vim|nodejs).*/(tags|debian_defaults)
    | usr/share/fonts/.*/\.uuid
    | usr/lib/python3/dist-packages/shiboken6/files\.dir/.*          # from pyside-start
    | etc/(passwd|group|shadow|gshadow|subuid|subgid)-?             # see "user" and "group" in the list
    | etc/(ld\.so\.cache|machine-id|hostname|hosts|mtab|resolv\.conf|fstab|adjtime|localtime|timezone|locale\.gen|\.pwd\.lock|\.updated)
    | usr/lib/\.updated | var/\.updated | etc/ssl/(certs|private)/.* | etc/ca-certificates\.conf | etc/console-setup/cached.*
    | etc/postgresql/.* | etc/apparmor\.d/cache.* | etc/alternatives/.*
    | etc/rc[0-6S]\.d/.* | etc/xml/.* | etc/sgml/.*
    | .*\.qmlc                                                       # Qt takes one only for a source of the same time
    | .*/__pycache__(/.*)? | .*\.pyc | .*\.(distrib|dpkg-divert.*|valcon-debian)
    )$""", re.X)
LARGE = 200 * 2**20


def paths(root):
    """Every file and link of the image. /usr/bin, not /bin, as the folders of today are."""
    for top in FOLDERS:
        for folder, folders, files in os.walk(root / top):
            for name in files + [name for name in folders if os.path.islink(os.path.join(folder, name))]:
                yield "/" + os.path.relpath(os.path.join(folder, name), root)


def merged(path):
    return "/usr" + path if re.match(r"/(bin|sbin|lib|lib64)/", path) else path


def debian(root):
    """What Debian's packages say about their files: {path: MD5 or None}."""
    known = {}
    info = root / "var/lib/dpkg/info"
    for file in info.glob("*.list"):
        for line in file.read_text("utf-8").splitlines():
            known.setdefault(merged(line))
    for file in info.glob("*.md5sums"):
        for line in file.read_text("utf-8").splitlines():
            md5, name = line.split(None, 1)
            known[merged("/" + name)] = md5
    for md5, name in conffiles(root):
        known[merged(name)] = md5
    return known


def conffiles(root):
    for line in (root / "var/lib/dpkg/status").read_text("utf-8").splitlines():
        if match := re.fullmatch(r" (/\S.*) ([0-9a-f]{32})( obsolete)?", line):
            yield match[2], match[1]


def digest(path, kind="sha256"):
    if os.path.islink(path):
        return "->" + os.readlink(path)
    with open(path, "rb") as file:
        return hashlib.file_digest(file, kind).hexdigest()


def only_live(root):
    """What only the live system has: finish-install takes these files and packages away when Valcon is installed."""
    script = root / "usr/share/valcon/finish-install"
    if not script.exists():
        return re.compile("(?!)"), set()
    text = script.read_text("utf-8").replace("\\\n", " ")
    lines = text.splitlines()
    for name, value in re.findall(r"^(\w+)=(/\S+)$", text, re.M):
        lines = [line.replace(f'"${name}"', value) for line in lines]
    files = [word for line in lines if line.startswith("rm -rf /") for word in line.split()[2:]]
    files += ["/usr/sbin/" + word for line in lines if line.startswith("for tool in ") for word in line[12:].split(";")[0].split()]
    files += [word for line in lines if line.startswith("dpkg-divert") and "--remove /" in line for word in line.split() if word.startswith("/")]
    packages = {word for line in lines if line.startswith("apt-get purge -y ") for word in line.split()[3:]}
    if not files or not packages:
        sys.exit(f"{script} no longer says what it removes in the way that image-update.py reads")
    return re.compile("(" + "|".join(map(re.escape, files)) + ")(/.*)?$"), packages


def special(real, state):
    """Rights that make a program of Debian's more than a normal one, and that a hook can give or take."""
    found = [format(stat.S_IMODE(state.st_mode), "04o")] if state.st_mode & 0o6000 and stat.S_ISREG(state.st_mode) else []
    return " ".join(found + capability(real)) if state.st_mode & 0o6111 else ""


def capability(real):
    try:
        return ["cap=" + os.getxattr(real, "security.capability", follow_symlinks=False).hex()]
    except OSError:
        return []


def condition(real, root):
    """The mode, with an owner that isn't root and capabilities, and the contents of a file."""
    if real.is_symlink():
        return "link", digest(real)
    state = real.lstat()
    mode = [format(stat.S_IMODE(state.st_mode), "04o")]
    if state.st_uid or state.st_gid:
        names = []
        for file, number in ("passwd", state.st_uid), ("group", state.st_gid):
            lines = (line.split(":") for line in (root / "etc" / file).read_text("utf-8").splitlines())
            names.append(next((line[0] for line in lines if line[2] == str(number)), str(number)))
        mode.append("owner=" + ":".join(names))
    return " ".join(mode + capability(real)), digest(real)


def scan(root):
    """The image's list, one tuple for each line: what it is, its mode and contents, its name."""
    known = debian(root)
    live, live_packages = only_live(root)
    diversions = (root / "var/lib/dpkg/diversions").read_text("utf-8").splitlines()
    diversions = [parts for parts in zip(*[iter(diversions)] * 3) if parts[2] == ":" and not live.match(parts[0])]
    aside = {moved for original, moved, package in diversions}     # Debian's files, out of the way
    for path in paths(root):
        real = root / path[1:]
        state = real.lstat()
        if IGNORED.match(path) or live.match(path) or path in aside or not (stat.S_ISLNK(state.st_mode) or stat.S_ISREG(state.st_mode)):
            continue
        # The links of update-alternatives, which each package makes on the computer itself.
        if real.is_symlink() and os.readlink(real).startswith("/etc/alternatives/"):
            continue
        what = "file"
        if path in known:
            if rights := special(real, state):
                yield "rights", rights, "-", path
            md5 = known[path]
            if real.is_symlink() or md5 is None or digest(real, "md5") == md5:
                continue
            what = "changed"    # Debian's file, with Valcon's contents
        yield what, *condition(real, root), path
    status = (root / "var/lib/dpkg/status").read_text("utf-8")
    automatic = (root / "var/lib/apt/extended_states")
    automatic = set(re.findall(r"^Package: (\S+)\n(?:Architecture: .*\n)?Auto-Installed: 1$", automatic.read_text("utf-8"), re.M)) if automatic.exists() else set()
    for part in status.split("\n\n"):
        if "\nStatus: install ok installed" in part:
            name, version = (re.search(rf"^{key}: (.*)$", part, re.M)[1] for key in ("Package", "Version"))
            own = "own" if "~valcon" in version or "\nMaintainer: CAZO NET" in part else "auto" if name in automatic else "asked"
            if name not in live_packages:
                yield "package", own, version, name
    for kind in "passwd", "group":
        for line in (root / "etc" / kind).read_text("utf-8").splitlines():
            yield "user" if kind == "passwd" else "group", "-", "-", line.split(":")[0]
    for original, moved, package in diversions:
        yield "diversion", "-", moved, original
    for line in (root / "var/lib/dpkg/statoverride").read_text("utf-8").splitlines():
        user, group, mode, path = line.split(None, 3)
        yield "mode", mode, f"{user}:{group}", path


def read(file):
    return [tuple(line.split("\t")) for line in file.read_text("utf-8").splitlines()]


def number(file):
    """0.2.0, 0.2.0+1, 0.2.0+2 ... 0.2.0+10"""
    return [int(part) for part in re.findall(r"\d+", file.stem)]


def there(root, name):
    """The image has this file itself, not only one of that name behind a link that took its folder's place."""
    real = root / name[1:]
    return real.parent.resolve() == root.resolve() / name[1:].rpartition("/")[0] and (real.is_symlink() or real.is_file())


def compare(root, new, images):
    """What an update brings: {path: (mode, contents)}, what it takes away, everything else that changed, and all contents so far."""
    contents = {}     # {path: every "contents" that Valcon gave it, the oldest first}
    first = {(what, name): (mode, value) for what, mode, value, name in images[0]}
    now = {(what, name): (mode, value) for what, mode, value, name in new}
    for image in images:
        for what, mode, value, name in image:
            if what in ("file", "changed") and value not in contents.setdefault(name, []):
                contents[name].append(value)

    def files(lines):
        return {name: state for (what, name), state in lines.items() if what in ("file", "changed")}

    before, after = files(first), files(now)
    # What one of the updates in between changed comes again, also when it is now as it was at first.
    touched = {name for image in images[1:] for what, mode, value, name in image if what in ("file", "changed") and before.get(name) != (mode, value)}
    bring = {name: state for name, state in after.items() if before.get(name) != state or name in touched}
    gone = {name for name in contents if name not in after}
    # Not Valcon's any more, but there: a file of Debian's that Valcon had changed, or one that a package brings now.
    # Any other one that is still there was in a list only because an earlier image-update.py counted it: it stays as it is.
    debians = debian(root)
    for name in [name for name in gone if there(root, name)]:
        gone.remove(name)
        if name in debians or os.path.islink(root / name[1:]) and os.readlink(root / name[1:]).startswith("/etc/alternatives/"):
            bring[name] = condition(root / name[1:], root)
    other = sorted((what, name, first.get((what, name)), now.get((what, name))) for what, name in first.keys() | now.keys()
                   if what not in ("file", "changed") and first.get((what, name)) != now.get((what, name)))
    return bring, gone, other, contents


def stops(root, other, packages):
    """Changes that need a step in valcon-system.postinst, or a package that is missing."""
    postinst = (IMAGES.parent / "valcon-system.postinst").read_text("utf-8")
    accounts = {part for file in (root / "usr/lib/sysusers.d").glob("*.conf")
                for part in re.findall(r"^[ugr]!?\s+(\S+)", file.read_text("utf-8"), re.M)}
    for what, name, before, after in other:
        if what in ("user", "group") and after and name in accounts:
            continue     # systemd-sysusers makes it
        if what == "diversion" and after and not before:
            continue     # place-files does it
        if what == "package":
            if after and after[0] == "own" and name not in OWN and packages:
                version = after[1].split(":", 1)[-1]
                if not list(packages.glob(f"{name}_{version}_*.deb")):
                    yield f"{packages} has no {name} {after[1]}, which the image has"
        elif f"# {what} {name}\n" not in postinst:
            yield (f"{what} {name}: was {before and ' '.join(before)}, is {after and ' '.join(after)}. Add a step to "
                   f"valcon-system.postinst, with the line \"# {what} {name}\" above it")


def in_package(path):
    """dpkg replaces these by itself. A name without Valcon's could come from a package of Debian's as well, and then neither
    of the two would install: such a file is put in place by place-files."""
    return path.startswith("/usr/") and not path.startswith("/usr/local/") and "valcon" in path.lower()


def tree(root, target, new, images, packages):
    bring, gone, other, contents = compare(root, new, images)
    problems = list(stops(root, other, packages))
    debians = debian(root)
    valcons = {name for what, mode, value, name in new if what == "file"}
    # dpkg leaves a folder where it is when a link takes its place, and writes through a link that became a folder.
    folders = {str(parent) for name in contents for parent in pathlib.PurePosixPath(name).parents}
    turned = {name for name in bring if name in folders or any(str(parent) in contents for parent in pathlib.PurePosixPath(name).parents)}
    in_image = {name for what, mode, value, name in images[0] if what in ("file", "changed")}
    # First of all: a file of Debian's moves out of the way, and Debian's next version goes there as well.
    known = [("divert", "-", after[1], name) for what, name, before, after in other if what == "diversion" and after and not before]
    # Before the new files: a folder can take the place of a link, and the other way around.
    for name in sorted(gone):
        known += [("gone", "-", old, name) for old in contents[name]]
    for name, (mode, value) in sorted(bring.items()):
        source = root / name[1:]
        if source.lstat().st_size > LARGE:
            problems.append(f"{name} has {source.lstat().st_size // 2**20} MB. Give it a package of its own")
            continue
        direct = in_package(name) and name in valcons and name not in turned
        goal = pathlib.Path(f"{target}{'' if direct else FILES + '/files'}{name}")
        goal.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, goal, follow_symlinks=False)
        if not direct:
            known.append(("place", mode, value, name))
            known += [("known", "-", old, name) for old in contents.get(name, []) if old != value]
            if name not in valcons and debians.get(name):     # as Debian made it
                known.append(("known", "-", "md5:" + debians[name], name))
            if name in in_image or name not in valcons:
                known.append(("image", "-", "-", name))
        elif " " in mode:
            known.append(("rights", mode, value, name))     # a package can't carry these
    if problems:
        sys.exit("\n".join(["An update can't carry this yet, see packaging/README.md:"] + problems))
    added = [(name, after) for what, name, before, after in other if what == "package" and after]
    old = {name for what, name, before, after in other if before}
    for end, names in (("needs", [name for name, after in added if after[0] == "asked" and name not in old]),
                       ("built", [f"{name} {after[1]}" for name, after in added if "~valcon" in after[1]])):
        pathlib.Path(f"{target}.{end}").write_text("".join(name + "\n" for name in names), "utf-8")
    folder = pathlib.Path(f"{target}{FILES}")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "known").write_text("".join("\t".join(line) + "\n" for line in known), "utf-8")


def main(command, root, *rest):
    root = pathlib.Path(root)
    new = sorted(scan(root), key=lambda line: (line[0], line[3], line))
    if command == "list":
        print("\n".join("\t".join(line) for line in new))
        return
    images = [read(file) for file in sorted(IMAGES.glob("*.list"), key=number)]
    if not images:
        sys.exit(f"{IMAGES} has no list of a published image, see packaging/README.md")
    bring, gone, other, contents = compare(root, new, images)
    if command == "diff":
        for name in sorted(bring):
            print("+", name)
        for name in sorted(gone):
            print("-", name)
        for what, name, before, after in other:
            print("!", what, name, before and " ".join(before), "=>", after and " ".join(after))
    elif command == "tree":
        tree(root, pathlib.Path(rest[0]), new, images, pathlib.Path(rest[1]) if rest[1:] else None)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    main(*sys.argv[1:])
