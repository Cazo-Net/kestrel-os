"""What to call a package where a person reads a list of them, such as the updates that wait.

A tool by others shows the name that its makers gave it, and Valcon's own packages say what they are. Debian's
other packages keep their names. The "valcon" command has its own copy of this file, which cli/install.sh makes.
"""
import pathlib

TOOLS = pathlib.Path("/usr/share/valcon-tools")
OWN = {
    "valcon-system": "Valcon's apps and settings",
    "valcon-cli": "The valcon command",
    "valcon-archive-keyring": "Valcon's update server and its key",
    "valcon-tools": "Menu and helpers of the testing tools",
    "valcon-opencl-icd": "Stand-in for Hashcat's large backend",
    # Programs by others that Valcon builds itself.
    "valcon-ai-runtime": "llama.cpp",
    "valcon-xwayland-satellite": "xwayland-satellite",
    "valcon-nvidia-modules": "NVIDIA kernel modules",
}


def rows(name, folder):
    try:
        text = (folder / name).read_text(errors="replace")
    except OSError:
        return []
    return [line.split("|") for line in text.splitlines() if line.strip() and not line.startswith("#")]


def known(folder=None):
    """{package: title}. The tools are in the lists that the package valcon-tools brings; without it, only Valcon's own."""
    folder = folder or TOOLS
    names = {row[0]: row[1] for row in rows("names.list", folder) if len(row) == 2}
    found = {row[6]: names.get(row[1]) for row in rows("tools.list", folder) if len(row) == 8 and row[2] == "debian"}
    for row in rows("packaging.list", folder):
        if len(row) == 6:     # the package, and the empty one with its old name that an update leaves behind
            found[row[1]] = found[row[3]] = names.get(row[0])
    return {package: title for package, title in found.items() if title} | OWN


def titled(found, package=lambda one: one, folder=None):
    """[(title, entry)] for the entries of found, in their order. Of two packages with one title, such as a tool's
    package and the empty one with its old name, only the first is in it."""
    titles, seen, shown = known(folder), set(), []
    for one in found:
        title = titles.get(package(one), package(one))
        if title not in seen:
            seen.add(title)
            shown.append((title, one))
    return shown
