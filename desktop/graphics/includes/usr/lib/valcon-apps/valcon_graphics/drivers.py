"""The graphics drivers that this computer's cards can use, beyond those in Valcon. Changing them needs root."""
import contextlib
import os
import pathlib
import pwd
import re
import secrets
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field

from valcon_apps import addon
from valcon_apps.addon import Problem, say
from valcon_graphics import cards

DATA = pathlib.Path("/usr/share/valcon-graphics")
STATE = pathlib.Path("/var/lib/valcon-graphics")
GAMING = "/var/lib/valcon-gaming/state.json"
# Steam is a 32-bit program, so it needs 32-bit parts of NVIDIA's driver. The Gaming add-on
# records them, because nothing else uses them.
STEAM_PART = "nvidia-driver-libs:i386"
# One of NVIDIA's packages makes this system account and does not delete it.
ACCOUNT = "nvidia-persistenced"
# dkms builds the driver and signs it with this key, which it makes the first time.
KEY = pathlib.Path("/var/lib/dkms/mok.pub")


@dataclass(frozen=True)
class Driver:
    name: str
    title: str
    short: str  # what it is called while it is added or removed
    about: str
    packages: tuple
    gigabytes: int  # the free space that adding it needs
    changes: tuple
    warnings: tuple
    terms: str = ""
    files: dict = field(default_factory=dict)
    # Instead of a package source: a list of the packages on a website, with their checksums.
    pinned: str = ""
    # The parts of Debian's backports that it takes packages from.
    backports: tuple = ()
    # An entry for the start menu: its text and where it goes.
    entry: tuple = ()

    def record(self):
        return addon.Record(STATE / f"{self.name}.json")

    @property
    def nvidia(self):
        return self.name.startswith("nvidia")


def files(name, *more):
    return {f"{name}.pref": f"/etc/apt/preferences.d/valcon-{name}.pref", **dict(more)}


def source(name):
    return f"/etc/apt/sources.list.d/valcon-{name}.sources"


BUILT_HERE = (
    ("Tools to build the driver", "It is built on this computer, now and after each update of the system's core. That "
     "needs a compiler. This is more software to keep updated, and more that an attacker could use."),
    ("The newest system core from Debian", "It is updated now if yours is older, so that the driver fits. It stays if "
     "you remove the driver."))
BLACK = ("If the display stays black then, restart again, tap F4 until the start menu shows and choose \"Valcon OS (if the "
         "screen stays black)\".")
NVIDIA_WARNINGS = (
    f"You need to restart the computer afterwards. {BLACK}",
    "You accept NVIDIA's terms with NVIDIA, not with CAZO NET.",
    "If a client's rules forbid closed software on this computer, don't add this.")
NVIDIA_TERMS = "https://www.nvidia.com/en-us/drivers/nvidia-license/"
# nvidia-driver draws, for the desktop and games. nvidia-driver-cuda computes, for Blender.
# openssl makes the key that signs the driver. dkms goes on without it, and Secure Boot refuses the result.
NVIDIA = Driver(
    name="nvidia",
    title="NVIDIA's driver",
    short="NVIDIA's driver",
    about="Valcon starts with a free driver for your card. It shows the desktop, but games and 3D are slower with it, "
          "and Blender can't render on the card. NVIDIA's own driver uses the whole card.",
    packages=("nvidia-driver", "nvidia-driver-cuda", "linux-headers-amd64", "openssl"),
    gigabytes=4,
    changes=(
        ("NVIDIA's driver, which is mostly closed source", "The part in the system's core is open. The rest, and the "
         "software inside the card, is not. It runs with full rights, and neither CAZO NET nor Debian can check what it does."),
        ("One more package source", "NVIDIA's own, limited to the driver. From then on, NVIDIA's updates come with your others."),
        *BUILT_HERE),
    warnings=NVIDIA_WARNINGS,
    terms=NVIDIA_TERMS,
    files=files("nvidia", ("nvidia.sources", source("nvidia"))))
NVIDIA_580 = Driver(
    name="nvidia-580",
    title="NVIDIA's driver for older cards",
    short="NVIDIA's driver",
    about="Valcon starts with a free driver for your card. It shows the desktop, but it can't run the card at full speed. "
          "NVIDIA's own driver can. NVIDIA keeps version 580 of it for cards from the GTX 750 to the GTX 1080.",
    packages=("nvidia-driver", "nvidia-driver-cuda", "nvidia-kernel-dkms", "linux-headers-amd64", "openssl", "kbd"),
    gigabytes=4,
    changes=(
        ("NVIDIA's driver, which is closed source", "It runs with full rights in the system's core, and neither CAZO NET "
         "nor Debian can check what it does."),
        ("No package source, so no updates of its own", "NVIDIA signs this version in a way that Debian no longer accepts. "
         "So Valcon gets it from NVIDIA's site and compares it with checksums that are part of Valcon. A newer one comes "
         "with an update of Valcon, not with your other updates."),
        *BUILT_HERE),
    warnings=NVIDIA_WARNINGS,
    terms=NVIDIA_TERMS,
    files={"nvidia-580-sleep.conf": "/etc/systemd/system/systemd-suspend.service.d/valcon-nvidia-580.conf"},
    pinned="nvidia-580.list")
SIGNING = ("A signing key", "This computer uses Secure Boot, which lets only approved software start. A key is made here to "
           "sign the driver, and you approve it when you restart. Someone who gets administrator rights could use it to "
           "add their own code to the system's core.")
VULKAN = "mesa-vulkan-drivers"
MESA = Driver(
    name="mesa",
    title="Newer drivers for games",
    short="newer drivers",
    about="The free drivers for your card are part of Valcon. Debian also has a newer version of the part that games use, "
          "called Vulkan. Many new games need it, and newer cards are faster with it.",
    packages=(VULKAN,),
    gigabytes=1,
    changes=(
        ("A newer version of the free Vulkan drivers", "Games and some 3D programs use them. Your desktop keeps the drivers "
         "it has."),
        ("One more Debian package source", "Debian's backports, limited to these drivers. Their updates come with your "
         "others, but Debian's security team does not look after them."),
    ),
    warnings=("Restart programs that use 3D, such as Steam, afterwards.",),
    files=files("mesa"),
    backports=("main",))
AMD = Driver(
    name="amd",
    title="AMD's rendering runtime",
    short="AMD's runtime",
    about="Games and Blender's working view already use your AMD graphics. This is only for Blender's final renders "
          "with Cycles, which use the processor without it.",
    packages=("amdrocm-runtime",),
    gigabytes=3,
    changes=(
        ("AMD's runtime, called ROCm HIP", "It comes from AMD, not from Debian. It takes 1.2 GB on your disk."),
        ("One more package source", "AMD's own, limited to this runtime. From then on, AMD's updates come with your others."),
        ("Access to the card for computing", "Whoever is at the screen gets it, and every program they run."),
    ),
    warnings=("Restart the computer afterwards.",),
    files=files("amd", ("amd.sources", source("amd")), ("amd.rules", "/etc/udev/rules.d/70-valcon-amd.rules")))
CORE, CORE_HEADERS = "linux-image-amd64", "linux-headers-amd64"
HARDWARE = Driver(
    name="hardware",
    title="Newer Linux for new hardware",
    short="newer Linux",
    about="For a computer or a graphics card that is newer than Valcon, or when Wi-Fi, sound or sleep don't work on a new "
          "laptop. It brings Debian's newer Linux and drivers. If everything works here, you don't need it.",
    packages=(CORE,),
    gigabytes=3,
    changes=(
        ("A newer Linux, the core of the system", "It knows more hardware. The one you have stays beside it, so you can always "
         "start with that."),
        ("Newer firmware and graphics drivers", "The software that runs inside Wi-Fi, sound and graphics chips, and the free "
         "drivers that draw the desktop."),
        ("One more Debian package source", "Debian's backports, limited to these parts. Their updates come with your others, but "
         "Debian's security team does not look after them, so fixes can take longer."),
    ),
    warnings=("The download is about 400 MB. Restart the computer afterwards.",
              "If it doesn't start well then, restart again, tap F4 until the start menu shows and choose \"Valcon OS with the "
              "standard Linux\". Then remove this here."),
    files=files("hardware"),
    backports=("main", "non-free-firmware"),
    entry=("boot-menu-hardware", "/etc/grub.d/43_valcon-hardware"))
# The packages that HARDWARE takes from the backports, with those that come along. The Vulkan drivers belong to MESA.
NEWER = re.compile(r"linux-(image|binary|modules|base|headers|kbuild)\b|firmware-|mesa-(libgallium|va-drivers|vdpau-drivers)\b"
                   r"|lib(gl1-mesa-dri|glx-mesa0|egl-mesa0|gbm1)\b")
DRIVERS = {driver.name: driver for driver in (NVIDIA, NVIDIA_580, MESA, AMD, HARDWARE)}


def has_account():
    return any(user.pw_name == ACCOUNT for user in pwd.getpwall())


def for_nvidia():
    """The driver from NVIDIA that runs the NVIDIA cards here, or None. Driver 580 also runs newer cards beside an old one."""
    found = [card.device for card in cards.cards() if card.vendor == cards.NVIDIA and card.device >= cards.MAXWELL]
    return None if not found else NVIDIA_580 if min(found) < cards.TURING else NVIDIA


def nvidia_here():
    """The driver from NVIDIA that is installed, or None."""
    return next((driver for driver in (NVIDIA, NVIDIA_580) if driver.record()), None)


def fits(driver):
    """True if this computer has a card that the driver is for."""
    if driver is HARDWARE:
        return True  # it is also for Wi-Fi, sound and everything else
    if driver.nvidia:
        return driver is for_nvidia()
    return cards.amd_renders() if driver is AMD else any(card.in_mesa for card in cards.cards())


def for_games():
    """The drivers that games on this computer need, and that are not here yet."""
    nvidia, here = for_nvidia(), [driver for driver in DRIVERS.values() if driver.record().get("finished")]
    # The free driver is only for the NVIDIA cards that NVIDIA's own one leaves out.
    free = any(card.in_mesa and not (nvidia and card.vendor == cards.NVIDIA) for card in cards.cards())
    wanted = [MESA] if free and MESA not in here else []
    return wanted + ([nvidia] if nvidia and not any(driver.nvidia for driver in here) else [])


def too_new(card):
    """True if this card may need HARDWARE."""
    return card.vendor in (cards.AMD, cards.INTEL) and not card.driver and not left_out() and not HARDWARE.record()


def changes(driver):
    return driver.changes + ((SIGNING,) if driver.nvidia and secure_boot() else ())


def information(driver):
    lines = [driver.about, "", "What it adds:"] + [f"  - {title}. {text}" for title, text in changes(driver)]
    lines += ["", "Before you choose:"] + [f"  - {text}" for text in driver.warnings]
    return "\n".join(lines + (["", f"NVIDIA's terms: {driver.terms}"] if driver.terms else []))


def refresh(path):
    """Read one package source, and stop if it can't be reached or its signature is wrong."""
    addon.apt("update", "-o", f"Dir::Etc::sourcelist={path}", "-o", "Dir::Etc::sourceparts=-",
              "-o", "APT::Get::List-Cleanup=0", "-o", "APT::Update::Error-Mode=any")


@contextlib.contextmanager
def packages_of(driver, architecture, names):
    """What to tell apt for these packages: their names, or the files of a driver that has no package source."""
    if not driver.pinned:
        yield names
        return
    lines = (DATA / driver.pinned).read_text().splitlines()
    site = re.search(r"https?://\S+", lines[0])[0]
    wanted = [line.split() for line in lines if line.endswith(f"_{architecture}.deb")]
    with tempfile.TemporaryDirectory(dir="/var/cache", prefix="valcon-graphics-") as folder:
        pathlib.Path(folder).chmod(0o755)  # apt reads them as a user without rights
        for number, (checksum, name) in enumerate(wanted):
            say(f"Getting {name}")
            with addon.span(.4 * number / len(wanted), .4 * (number + 1) / len(wanted)):
                addon.download(site + name, checksum, pathlib.Path(folder, name))
        ours = {name.split("_")[0] for _, name in wanted}
        with addon.span(.4, 1):
            yield [f"{folder}/{name}" for _, name in wanted] + [n for n in names if n.split(":")[0] not in ours]


def install(driver, live=False, without_card=False):
    if driver.record().get("finished"):
        raise Problem(f"{driver.title} is already installed.")
    if addon.is_live() and not live:
        raise Problem("Valcon is running from its live image, which loses everything at shutdown. "
                      "Install Valcon on this computer first.")
    if not fits(driver) and not without_card:
        raise Problem(f"{driver.title}: no graphics card here can use this.")
    for other in DRIVERS.values():
        if other.record().status() == "incomplete":
            say("An earlier change was cut short.")
            remove(other)
    if driver.nvidia and nvidia_here():
        raise Problem(f"Remove {nvidia_here().title} first.")
    if shutil.disk_usage("/var").free < driver.gigabytes * 10**9:
        raise Problem(f"At least {driver.gigabytes} GB of free disk space is needed.")
    record = driver.record()
    record.save(finished=False, packages=[], new_key=not KEY.exists(), new_account=not has_account())
    try:
        say(f"\n== Getting {driver.short}")
        addon.apt("update")
        for name, target in driver.files.items():
            addon.put(DATA / name, target)
        names = [*driver.packages]
        if driver.nvidia:
            names.append(CORE)  # the headers in Debian fit its newest kernel, so that has to come along
        add_backports(driver)
        if driver is MESA:
            names = vulkan_packages() or names
        elif driver is HARDWARE:
            names = keep_standard_core(record)
        if pathlib.Path(source(driver.name)).exists():
            refresh(source(driver.name))
        with addon.span(0, .9), packages_of(driver, "amd64", names) as packages:
            addon.add_packages(record, *packages, chosen=driver.packages)
        if driver.nvidia:
            check_module()
            with addon.span(.9, 1):
                add_steam_part()
        elif driver is HARDWARE and nvidia_here():
            check_module()
        elif driver is AMD:
            subprocess.run(["udevadm", "control", "--reload"])
            subprocess.run(["udevadm", "trigger", "--subsystem-match=kfd"])
        boot_menu(driver, True)
        record.save(finished=True)
    except (Exception, KeyboardInterrupt) as error:
        say(f"\n{error or 'Stopped.'}\nUndoing the changes made so far.")
        remove(driver)
        raise Problem(f"{driver.title}: not added. {error}") from None
    say(f"\n{driver.title}: installed.")
    if driver.nvidia and blocked():
        approve()
    elif driver is not MESA:
        say("Restart the computer to use it." + (f" {BLACK}" if driver.nvidia else ""))


def vulkan_packages():
    """The free Vulkan drivers that are installed. The 64-bit and the 32-bit one have to be of the same version."""
    return sorted(addon.installed() & {VULKAN, f"{VULKAN}:i386"})


def add_backports(driver):
    """Add Debian's backports for this driver, unless this system has them already."""
    if text := "".join(addon.debian_source(part, "-backports") for part in driver.backports):
        addon.put("# Added by Valcon Graphics for newer drivers, and deleted when they are removed.\n" + text, source(driver.name))


def older(packages):
    """Go back to the versions that belong to this Debian."""
    wanted = []
    for package in packages:
        lines = addon.output("apt-cache", "madison", package.split(":")[0]).splitlines()
        if version := next((line.split("|")[1].strip() for line in lines if "-backports/" not in line), ""):
            wanted.append(f"{package}={version}")
    return wanted


def go_back(packages, *gone):
    """Install Debian's own versions of these packages again, and take away the ones in gone in the same step."""
    if (wanted := older(packages)) or gone:
        along = addon.came_along(packages)
        # Again even if this is the version here, because an interruption can leave it half unpacked.
        # Firmware moves between its packages from one version to the next, so they may overwrite each other's files.
        addon.apt("install", "-y", "--no-install-recommends", "--reinstall", "--allow-downgrades", "--purge",
                  "-o", "Dpkg::Options::=--force-overwrite", *wanted, *(f"{package}-" for package in gone))
        addon.mark_auto(along)


def from_backports():
    """The packages of HARDWARE that are here in a version from Debian's backports."""
    here = addon.native()
    rows = addon.output("dpkg-query", "-W", "-f", "${binary:Package}\t${Version}\t${db:Status-Abbrev}\n").splitlines()
    return {name.removesuffix(here) for name, version, status in (row.split("\t") for row in rows)
            if "~bpo" in version and status[1] not in "nc" and NEWER.match(name)}


def keep_standard_core(record):
    """Keep Debian's own core when the newer one comes. Returns the packages to get in their newer version."""
    here = addon.installed()
    cores = sorted(name for name in here if re.match(r"linux-image-\d", name))
    record.save(had=sorted(from_backports()), kept=sorted(addon.came_along(cores)))
    if record["kept"]:  # apt would call them unneeded, because the newest core is another one now
        addon.run("apt-mark", "manual", *record["kept"], stdout=subprocess.DEVNULL)
    return [CORE] + sorted(name for name in here if name != CORE and NEWER.match(name)
                           and not re.match(r"linux-(?!headers-amd64|base$)", name))


def standard_core(record):
    """Take HARDWARE's packages away, and put the versions of this Debian in their place."""
    before = addon.installed()
    # Written down first: when this is cut short, a package can have its older version already, but only half unpacked.
    newer = (from_backports() - {*record.get("had", [])}) | before.intersection(record.get("leaving", []))
    record.save(leaving=sorted(newer))
    # First the core that the computer will start with, so that there is one at every moment.
    if first := newer & {CORE, CORE_HEADERS}:
        with addon.span(0, .4):
            go_back(sorted(first))
    back = {name for name in newer - first if older([name])}
    with addon.span(.4, .9):
        go_back(sorted(back), *sorted(newer - first - back))
    addon.mark_auto(addon.installed() & {*record.get("kept", [])})
    if driver := nvidia_here():  # what it needs for the older core goes when it goes
        ours, new = driver.record(), {name for name in addon.installed() - before if "headers" in name or "kbuild" in name}
        ours.save(packages=sorted(new.union(ours["packages"])))
        addon.mark_auto(new)


def boot_menu(driver, offered):
    """Offer a start without this in the start menu, for when it doesn't work here."""
    if not driver.entry:
        return
    text, entry = driver.entry[0], pathlib.Path(driver.entry[1])
    if offered:
        addon.put(DATA / text, entry)
        entry.chmod(0o755)
    else:
        entry.unlink(missing_ok=True)
    if pathlib.Path("/boot/grub/grub.cfg").exists():
        addon.run("update-grub")


def next_core():
    """The version of the core that starts next."""
    return re.search(r"linux-image-(\S+)", addon.output("dpkg-query", "-W", "-f", "${Depends}", CORE))[1]


def check_module():
    """Make sure that the driver was built for the kernel that starts next."""
    kernel = next_core()
    if subprocess.run(["modinfo", "-k", kernel, "nvidia"], stdout=subprocess.DEVNULL).returncode:
        raise Problem(f"The driver could not be built for this system ({kernel}).")


def add_steam_part():
    """Let Steam use NVIDIA's driver, if both are here. Both add-ons call this, whichever comes second."""
    gaming, driver = addon.Record(GAMING), nvidia_here()
    if gaming and driver:
        with packages_of(driver, "i386", [STEAM_PART]) as packages:
            addon.add_packages(gaming, *packages, chosen=[STEAM_PART])


def drop_steam_part():
    gaming = addon.Record(GAMING)
    if gaming:
        addon.drop(gaming, [p for p in gaming["packages"] if "nvidia" in p], [STEAM_PART])


def remove(driver):
    record = driver.record()
    if not record:
        raise Problem(f"{driver.title}: not installed.")
    say(f"\n== Removing {driver.short}")
    addon.mend(record)
    if driver.nvidia:
        drop_steam_part()
    for target in driver.files.values():
        pathlib.Path(target).unlink(missing_ok=True)
    if driver is MESA:
        go_back(vulkan_packages())
    elif driver is HARDWARE:
        standard_core(record)
    # Only now, because apt does nothing at all when it can't find the version of a package that is half unpacked.
    pathlib.Path(source(driver.name)).unlink(missing_ok=True)
    for other in DRIVERS.values():
        if other is not driver and other.record():
            add_backports(other)  # it may have used the source of this one
    subprocess.run(["apt-get", "-q", "update"], stdin=subprocess.DEVNULL)  # drop the old package lists
    addon.remove_packages(record, *driver.packages)
    boot_menu(driver, False)
    if driver.nvidia:
        if record["new_account"] and has_account():
            addon.run("userdel", ACCOUNT)
        if record["new_key"] and not shutil.which("dkms"):
            # Without its secret half, nobody can sign anything with the key that Secure Boot accepted.
            shutil.rmtree(KEY.parent, ignore_errors=True)
    record.delete()
    if not any(STATE.iterdir()):
        STATE.rmdir()
    say(f"\n{driver.title}: removed." + ("" if driver is MESA else " Restart the computer."))


def brief(card):
    """What drives this card, in a few words."""
    version = pathlib.Path("/sys/module/nvidia/version")
    if card.virtual:
        return "A virtual machine, too slow for games"
    if card.driver == "nvidia":
        return "NVIDIA's driver " + (version.read_text().strip() if version.exists() else "")
    if card.nvidia:
        return "Restart to use its new driver" if waiting() else "A free driver, slower in games" if card.driver else "No driver yet"
    if card.driver == "radeon":
        return "Too old for most new games"
    if card.driver and card.vendor in (cards.AMD, cards.INTEL):
        return "Mesa " + re.split("[-+~]", addon.output("dpkg-query", "-W", "-f", "${Version}", VULKAN))[0]
    return "No driver for it here"


def left_out():
    """True if this start leaves the graphics drivers out, as the boot menu offers for a screen that stays black."""
    return "nomodeset" in pathlib.Path("/proc/cmdline").read_text().split()


def advice(card):
    """What this card can do now."""
    slow = "The processor draws the screen, which is slow."
    if not card.driver and left_out():
        return f"You started Valcon without this card's driver. {slow}"
    if card.virtual:
        return ("This is a virtual machine, where 3D is slower than on the computer itself. For games and heavy 3D "
                "work, install Valcon on the computer.")
    if card.vendor == cards.NVIDIA:
        if card.driver == "nvidia":
            return "Ready for games and 3D, with NVIDIA's driver."
        if waiting():
            return ("NVIDIA's driver is installed, but Secure Boot does not accept it yet." if blocked() else
                    f"NVIDIA's driver is installed. Restart the computer to use it. {BLACK}")
        too_old = card.device < cards.MAXWELL
        if not card.driver:
            return f"No driver runs this card now. {slow}" + ("" if too_old else " NVIDIA's own driver can run it.")
        return ("This card uses a free driver, which is slower in games and 3D." +
                (" It is too old for the drivers that NVIDIA still looks after." if too_old else ""))
    if not card.driver:
        return f"No driver runs this card. {slow}" + (" It may be newer than Valcon. A newer Linux can help." if too_new(card) else "")
    if card.driver == "radeon":
        return "This card works, but it is too old for most new games. Its driver is part of Valcon."
    if card.vendor in (cards.AMD, cards.INTEL):
        return "Ready for games and 3D. " + ("Games use the newer drivers from Debian." if MESA.record().get("finished") else
                                             "Its driver is part of Valcon, and new games can need a newer one.")
    return "This card shows the desktop, but it can't speed up games and 3D."


def too_slow(found):
    """What to do when the processor draws everything, although these cards are here."""
    if any(card.vendor == cards.VMWARE for card in found):
        return ("To try the computer's own card, shut down this virtual machine, open its settings in VMware, choose Display and "
                "turn on \"Accelerate 3D graphics\". If the desktop lags then, turn it off again.")
    if any(card.virtual for card in found):
        return "This virtual machine has no 3D graphics, or they are turned off in its settings."
    return "Restart the computer. If this stays, no driver here works with its graphics card."


def other_core():
    """True if the computer has to restart, because it runs another core than the one that HARDWARE brought or took away."""
    running = os.uname().release
    return bool(HARDWARE.record().get("finished")) and running != next_core() or not pathlib.Path("/lib/modules", running).exists()


def waiting():
    """True if NVIDIA's driver is installed, but does not run yet."""
    driver = nvidia_here()
    return bool(driver and driver.record()["finished"]) and not pathlib.Path("/sys/module/nvidia").exists()


def secure_boot():
    """True if this computer refuses drivers that are not signed with an approved key."""
    return "SecureBoot enabled" in subprocess.run(["mokutil", "--sb-state"], capture_output=True, text=True).stdout


def blocked():
    """True if Secure Boot does not accept the driver yet."""
    return secure_boot() and "already enrolled" not in subprocess.run(
        ["mokutil", "--test-key", KEY], capture_output=True, text=True).stdout


# How a person lets Secure Boot accept the driver. Two of the words are on its blue screen.
STEPS = (("Keep the code", "Take a photo. The next screens don't show it."),
         ("Restart", "When a blue screen opens, press any key."),
         ("Enroll MOK", "Choose that, then Continue, then Yes."),
         ("Type the code", "Press Enter, then choose Reboot."))


def approve():
    """Ask Secure Boot to accept the key. A person confirms it at the next start with the code that this prints."""
    if not KEY.exists():
        raise Problem("NVIDIA's driver is not installed.")
    code = f"{secrets.randbelow(10**8):08}"
    with tempfile.NamedTemporaryFile("w") as file:
        file.write(addon.output("mokutil", f"--generate-hash={code}"))
        file.flush()
        addon.output("mokutil", "--import", str(KEY), "--hash-file", file.name)
    addon.output("mokutil", "--timeout", "-1")  # wait at the blue screen, instead of starting after 10 seconds
    say("\n== One more step: let Secure Boot accept the driver")
    say(f"Code: {code}")
    for number, (name, how) in enumerate(STEPS, 1):
        say(f"{number}. {name}. {how}")
