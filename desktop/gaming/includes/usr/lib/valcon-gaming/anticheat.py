"""Some games have a strict anti-cheat, such as Fortnite. It only runs on a computer whose whole start it can check. This says
if this computer qualifies, and offers such a start."""
import pathlib
import re
import struct
import subprocess
import tempfile

from valcon_apps import addon
from valcon_graphics import drivers

EPIC = "https://www.easy.ac/support/articles#linux-setup"
# What Epic asks for on Debian. Debian's own core already has the rest.
OPTIONS = "lockdown=integrity iommu.passthrough=0 intel_iommu=on sysctl.kernel.kexec_load_disabled=1"
# Epic's own service. It starts when such a game does, and ends with it. Games install it through an administrator's password, which the
# gaming account can't give, and Heroic's sandbox doesn't let them out. So Valcon does it for them. Epic changes the file at any time.
SERVICE = "https://modules-cdn.eac-prod.on.epicgames.com/service/linux_x64/easyanticheat_eos_setup"
SERVED = pathlib.Path("/usr/local/bin/easyanticheat_eos")
UPDATER = "valcon-anticheat.timer"  # looks for a newer one in each start of this kind
ENTRY = pathlib.Path("/etc/grub.d/44_valcon-anticheat")
NAME = "valcon-anticheat"  # what the start menu calls it by
SYS = pathlib.Path("/sys")
PROC = pathlib.Path("/proc")
SECURE_BOOT = "firmware/efi/efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"

KEYS = "firmware/efi/efivars"
X509 = bytes.fromhex("a159c0a5e494a74a87b5ab155c2bf072")  # how the firmware marks a certificate in a list of keys
# The names of keys that Epic accepts: https://onlineservices.epicgames.com/news/introducing-easy-anti-cheat-linux-v2
ACCEPTED = {"Debian Secure Boot CA", "Canonical Ltd. Master Certificate Authority", "Fedora Secure Boot CA", "openSUSE Secure Boot CA",
            "SUSE Linux Enterprise Secure Boot CA", "Rocky Linux Secure Boot Root CA", "AlmaLinux Secure Boot CA"}


def read(path):
    try:
        return path.read_bytes()
    except OSError:
        return b""


def certificates(data):
    """The certificates in a list as the firmware keeps it."""
    while len(data) >= 28:
        size, head, each = struct.unpack_from("<III", data, 16)
        if size < 28 or each < 17:
            return
        for at in range(28 + head, min(size, len(data)) - each + 1, each):
            if data[:16] == X509:
                yield data[at + 16:at + each]
        data = data[size:]


def owner(certificate):
    """The name that a certificate was made out to. It comes after the name of who made it."""
    names = re.findall(rb"\x06\x03\x55\x04\x03[\x0c\x13\x14\x16](.)", certificate, re.S)
    if not names:
        return "a key without a name"
    at = [found.end() for found in re.finditer(rb"\x06\x03\x55\x04\x03[\x0c\x13\x14\x16].", certificate, re.S)][-1]
    text = certificate[at:at + names[-1][0]].decode("utf-8", "replace")
    return "".join(c if c.isprintable() else " " for c in text)[:80]


def own_keys():
    """The names of the keys that were added to this computer and that Epic doesn't know. One is enough for it to refuse, also if
    nothing uses that key any more. The boot loader leaves the list here, in several parts if it is long."""
    lists = sorted((SYS / KEYS).glob("MokListRT*-605dab50-e046-4300-abb6-3dd810dd8b23"))
    names = [owner(one) for place in lists for one in certificates(read(place)[4:])]
    return [name for name in dict.fromkeys(names) if name not in ACCEPTED]


def checks():
    """The conditions, as (name, True if this computer meets it, what that means or what to do)."""
    signed = read(SYS / SECURE_BOOT)[-1:] == b"\1"
    chip = read(SYS / "class/tpm/tpm0/tpm_version_major").strip() == b"2"
    shield = any((SYS / "class/iommu").glob("*")) or any((SYS / "firmware/acpi/tables" / name).exists() for name in ("DMAR", "IVRS"))
    own, keys = drivers.nvidia_here(), own_keys()
    signers = "All signed by Debian"
    if own:
        signers = "NVIDIA's driver is signed on this computer, and Epic doesn't accept that. No setting changes it."
    elif keys:
        signers = f"This computer also trusts a key that Epic doesn't know: {keys[0]}. It has to go first: mokutil --delete."
    return [
        ("Secure Boot", signed, "On" if signed else "Turn it on in your computer's BIOS."),
        ("TPM 2.0", chip, "Found" if chip else "Turn it on in the BIOS. It is also called fTPM or PTT."),
        ("Memory protection", shield, "Found" if shield else "Turn on IOMMU in the BIOS. It is also called VT-d or AMD-Vi."),
        ("Drivers", not own and not keys, signers),
    ]


def reported():
    """What players report that Fortnite's anti-cheat asks for besides, and this computer doesn't have: (name, what that means).

    It is their note in the list of games (anticheat-games.json): Linux 7.3 or newer, and a processor with AVX-512. Epic's
    conditions above don't name them, so they are warnings and stop nothing. Nothing is said where it can't be read.
    """
    found = []
    linux = re.match(rb"(\d+)\.(\d+)", read(PROC / "sys/kernel/osrelease"))
    if linux and (int(linux[1]), int(linux[2])) < (7, 3):
        found.append(("Linux", f"This start runs Linux {int(linux[1])}.{int(linux[2])}. Players report that the anti-cheat asks for 7.3 or newer. "
                               "Valcon's usual start has a newer one."))
    flags = re.search(rb"^flags\s*:(.*)$", read(PROC / "cpuinfo"), re.M)
    if flags and b"avx512f" not in flags[1].split():
        found.append(("Processor", "Players report that the anti-cheat asks for a processor with AVX-512, and this one doesn't have it. "
                                   "Then Fortnite may not start here, and no setting changes that."))
    return found


def strict():
    """True if the computer runs with such a start now."""
    return set(OPTIONS.split()) <= set(read(pathlib.Path("/proc/cmdline")).decode().split())


def served():
    """True if Epic's service is on this computer."""
    return SERVED.exists()


def serve(uid):
    """Get Epic's service, or a newer one, and let this account use it."""
    with tempfile.TemporaryDirectory(dir="/var/lib/valcon-gaming") as place:  # only root can open it
        setup = pathlib.Path(place) / "easyanticheat_eos_setup"
        addon.download(SERVICE, None, setup)
        if setup.read_bytes()[:4] != b"\x7fELF":
            raise addon.Problem("What came from Epic's server is not its anti-cheat service. Try again later.")
        setup.chmod(0o700)
        if not subprocess.run([setup, "verify-installation", "standalone", f"--uid={uid}"], capture_output=True).returncode:
            return  # the newest one is here
        if not subprocess.run(["systemctl", "--quiet", "is-active", "easyanticheat_eos.service"]).returncode:
            raise addon.Problem("A game is using Epic's anti-cheat service. Close it first.")
        addon.run(str(setup), "install", "standalone", f"--uid={uid}")


def offer(data, state, uid):
    """Get Epic's service, put the start in the start menu, and choose it for the next restart only."""
    if not pathlib.Path("/boot/grub/grub.cfg").exists():
        raise addon.Problem("This system doesn't start with Valcon's start menu.")
    if failed := [f"{name}: {text}" for name, good, text in checks() if not good]:
        raise addon.Problem("This computer doesn't qualify yet. " + " ".join(failed))
    if not served():
        state.save(anticheat_service=True)  # so it goes again with gaming
    serve(uid)
    addon.run("systemctl", "--quiet", "enable", UPDATER)
    addon.put(data / "boot-menu-anticheat", ENTRY)
    ENTRY.chmod(0o755)
    addon.run("update-grub")
    addon.run("grub-reboot", NAME)


def withdraw(state):
    subprocess.run(["systemctl", "--quiet", "disable", "--now", UPDATER])
    if state.get("anticheat_service") and served() and subprocess.run([SERVED, "uninstall", "standalone"]).returncode:
        addon.say(f"Epic's anti-cheat service could not be removed. Run: sudo {SERVED} uninstall standalone")
    if ENTRY.exists():
        ENTRY.unlink()
        if pathlib.Path("/boot/grub/grub.cfg").exists():
            subprocess.run(["grub-editenv", "/boot/grub/grubenv", "unset", "next_entry"])
            addon.run("update-grub")
