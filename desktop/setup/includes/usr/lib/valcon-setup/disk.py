"""The disk of a ready-made machine: encrypt it with the owner's password, then use all of it.

The download holds a small root partition in a LUKS2 volume with the "null" cipher, which
changes nothing, so the download stays small. Its key is the same for everyone and protects
nothing. encrypt() writes the whole partition again with AES and a key that is made on this
machine. Only after that does the partition grow, so the space it gains never held plain data.
"""
import json
import os
import re
import subprocess
from pathlib import Path

NAME = "valcon"
SHIPPED_KEY = Path("/etc/valcon-disk/key")
PARTITION = Path("/etc/valcon-disk/partition")   # its PARTUUID
STATE = Path("/etc/valcon-disk/state")               # the owner, while the disk is being encrypted
OPENER = [Path("/etc/initramfs-tools", p, "valcon-disk") for p in ("scripts/local-top", "hooks")]
ASIDE = [path.with_name(".valcon-disk") for path in OPENER]    # such names are left out
FINISH = Path("/etc/initramfs-tools/scripts/local-top/valcon-disk-finish")
CRYPTTAB = Path("/etc/crypttab")
SECRETS = Path("/run/valcon-setup-keys")         # in memory
# How much work each guess is. cryptsetup would measure the computer, which is busy at a first start.
COST = ["--pbkdf", "argon2id", "--pbkdf-memory", "1048576", "--pbkdf-parallel", "4", "--pbkdf-force-iterations", "4"]
CIPHER = ["--cipher", "aes-xts-plain64", "--key-size", "512"]


def device():
    return os.path.realpath("/dev/disk/by-partuuid/" + PARTITION.read_text().strip())


def available():
    return PARTITION.is_file() and Path("/dev/mapper", NAME).exists()


def cryptsetup(*args, **how):
    return subprocess.run(["cryptsetup", "--batch-mode", *args], check=True, text=True, **how)


class Key:
    """A password as a file in memory, for the time that a command needs it."""

    def __init__(self, secret):
        self.secret = secret

    def __enter__(self):
        SECRETS.mkdir(mode=0o700, exist_ok=True)
        self.path = SECRETS / f"{os.getpid()}-{id(self)}"
        with open(os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as f:
            f.write(self.secret)
        return str(self.path)

    def __exit__(self, *_):
        self.path.unlink()


def state():
    """The volume's header, as cryptsetup describes it."""
    return json.loads(cryptsetup("luksDump", "--dump-json-metadata", device(), stdout=subprocess.PIPE).stdout)


def slot_of(secret):
    """The number of the key slot that the password opens, or None."""
    with Key(secret) as key:
        result = subprocess.run(["cryptsetup", "open", "--test-passphrase", "--verbose", "--key-file", key, device()],
                                capture_output=True, text=True, env={**os.environ, "LC_ALL": "C"})
    found = re.search(r"Key slot (\d+) unlocked", result.stdout + result.stderr)
    return found[1] if result.returncode == 0 and found else None


def opens_with(secret):
    return slot_of(secret) is not None


def make_start_files():
    """What "update-initramfs -u -k all" does, safe in a power cut. GRUB doesn't read the journal of /boot. So the new
    file must be there completely before it gets the name of the old one, and the old one must not go before that."""
    for modules in sorted(Path("/usr/lib/modules").iterdir()):
        file = Path("/boot/initrd.img-" + modules.name)
        if not file.exists():
            continue
        new, old = Path(f"{file}.new"), Path(f"{file}.dpkg-bak")
        subprocess.run(["mkinitramfs", "-o", str(new), modules.name], check=True, stdout=subprocess.DEVNULL)
        os.sync()
        old.unlink(missing_ok=True)
        os.link(file, old)
        new.rename(file)
        os.sync()
        old.unlink()
        os.sync()


def add_password(secret):
    """Let the password open the disk, and make the next start ask for it."""
    if not opens_with(secret):
        with Key(secret) as key:
            cryptsetup("luksAddKey", *COST, "--key-file", str(SHIPPED_KEY), "--new-keyfile", key, device())
    uuid = cryptsetup("luksUUID", device(), stdout=subprocess.PIPE).stdout.strip()
    for path, hidden in zip(OPENER, ASIDE):
        if path.exists():   # not after a power cut in here
            path.rename(hidden)
    CRYPTTAB.write_text(f"{NAME} UUID={uuid} none luks,initramfs\n")
    try:
        make_start_files()
    except BaseException:
        put_opener_back()
        raise


def put_opener_back():
    CRYPTTAB.write_text("")
    for path, hidden in zip(OPENER, ASIDE):
        if hidden.exists():
            hidden.rename(path)


def drop_password():
    """The owner wants no encryption now, but the power went off after an earlier add_password()."""
    slots = state()["keyslots"]
    if len(slots) == 1:
        return
    shipped = slot_of(SHIPPED_KEY.read_text())
    if shipped is None:
        raise RuntimeError("The disk's own key does not open it.")
    put_opener_back()
    make_start_files()
    os.sync()   # until here, some start files may still ask for the password
    for slot in slots:
        if slot != shipped:
            cryptsetup("luksKillSlot", device(), slot)


def reencrypting(header):
    return any("reencrypt" in r for r in header["config"].get("requirements", {}).get("mandatory", []))


def encrypt(secret, progress):
    """Write the disk again with a new key. It stays in use meanwhile, and a power cut does no
    harm: the password opens it, and calling this again goes on where it stopped."""
    if reencrypting(state()):
        subprocess.run(["sh", str(FINISH), device()], check=True)
    header = state()
    running = reencrypting(header)
    left = [(s["encryption"], s.get("flags")) for s in header["segments"].values() if "backup" not in str(s.get("flags"))]
    if running and left == [("aes-xts-plain64", None)]:
        # FINISH should have seen to this. cryptsetup would encrypt everything a second time.
        raise RuntimeError("The end of the encryption could not be noted.")
    if running or any(not s["encryption"].startswith("aes") for s in header["segments"].values()):
        with Key(secret) as key:
            how = ["--resume-only"] if running else ["--key-slot", slot_of(secret), "--resilience", "checksum", *CIPHER, *COST]
            job = subprocess.Popen(["cryptsetup", "reencrypt", "--batch-mode", *how, "--key-file", key,
                                    "--progress-json", "--progress-frequency", "1", device()], stdout=subprocess.PIPE, text=True)
            for line in job.stdout:
                if line.startswith("{"):
                    now = json.loads(line)
                    progress(int(100 * int(now["device_bytes"]) / max(1, int(now["device_size"]))))
            if job.wait():
                raise subprocess.CalledProcessError(job.returncode, "cryptsetup reencrypt")
    after = state()
    used = [slot for d in after["digests"].values() if d["segments"] for slot in d["keyslots"]]
    if len(used) != 1 or any(s["encryption"] != "aes-xts-plain64" for s in after["segments"].values()):
        raise RuntimeError("The disk is not encrypted the way it should be.")
    # A power cut can leave keys that open nothing any more, or never did.
    for slot in after["keyslots"]:
        if slot not in used:
            cryptsetup("luksKillSlot", device(), slot)
    for path in (*ASIDE, FINISH, SHIPPED_KEY):
        path.unlink(missing_ok=True)


def grow(secret):
    """Give the partition, the volume and the file system the rest of the disk."""
    part = device()
    name = os.path.basename(part)
    number = Path("/sys/class/block", name, "partition").read_text().strip()
    whole = "/dev/" + os.path.basename(os.path.dirname(os.path.realpath(f"/sys/class/block/{name}")))
    subprocess.run(["sfdisk", "--no-reread", "--force", "-q", "-N", number, whole], input=", +\n", text=True, check=True,
                   stdout=subprocess.DEVNULL)
    subprocess.run(["partx", "--update", "--nr", number, whole], check=True)
    if secret:
        with Key(secret) as key:
            cryptsetup("resize", "--key-file", key, NAME)
    else:
        cryptsetup("resize", "--key-file", str(SHIPPED_KEY), NAME)
    kind = subprocess.run(["findmnt", "-no", "FSTYPE", "/"], check=True, capture_output=True, text=True).stdout.strip()
    command = ["btrfs", "filesystem", "resize", "max", "/"] if kind == "btrfs" else ["resize2fs", f"/dev/mapper/{NAME}"]
    subprocess.run(command, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
