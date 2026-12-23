"""Prove to someone else, such as a game studio, how this computer was started.

The security chip (TPM) keeps checksums of every step of the start, which no program can take back, and signs them.
It takes two rounds, so that nobody can send an old record or one from another computer's chip:

1. hello() says which chip this is, with the certificate from its maker, and makes a new signing key inside it.
2. The checker locks a random number so that only this chip and this key open it. answer() opens it, and lets the
   chip sign the checksums together with that number.

The other half is gaming/checker/check-start. Nothing is sent from here: both print JSON, for the caller to pass on."""
import base64
import json
import pathlib
import shutil
import subprocess

from valcon_apps.addon import Problem

PCRS = "sha256:0,1,2,3,4,5,6,7,8,9,14"
LOG = pathlib.Path("/sys/kernel/security/tpm0/binary_bios_measurements")
KEYS = pathlib.Path("/sys/firmware/efi/efivars/MokListRT-605dab50-e046-4300-abb6-3dd810dd8b23")
CERTIFICATE = "0x1c00002"  # where the TPM standard keeps the certificate of the RSA key
WORK = pathlib.Path("/run/valcon-gaming-proof")  # the key's file is useless outside this chip, and after a restart


def tpm(tool, *args):
    done = subprocess.run([f"tpm2_{tool}", *args, "-T", "device:/dev/tpmrm0"], cwd=WORK, capture_output=True, text=True)
    if done.returncode:
        raise Problem("The security chip refused: " + (done.stderr.strip() or tool).splitlines()[0])


def pack(data):
    return base64.b64encode(data).decode()


def hello():
    if not pathlib.Path("/dev/tpmrm0").exists():
        raise Problem("This computer has no TPM 2.0, or it is off in the BIOS.")
    if not shutil.which("tpm2_quote"):
        raise Problem("This needs Debian's tools for the security chip. Run: sudo apt install tpm2-tools")
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(mode=0o700)
    try:
        tpm("nvread", CERTIFICATE, "-C", "o", "-o", "chip.crt")
    except Problem:
        raise Problem("The maker's certificate is not stored in this security chip, so it can't be checked.") from None
    tpm("createek", "-c", "chip.ctx", "-G", "rsa", "-u", "chip.pub")
    tpm("createak", "-C", "chip.ctx", "-c", "key.ctx", "-G", "rsa", "-g", "sha256", "-s", "rsassa", "-u", "key.pub",
        "-n", "key.name")
    return {"chip": pack((WORK / "chip.crt").read_bytes()), "key": pack((WORK / "key.pub").read_bytes())}


def answer(question):
    try:
        locked = base64.b64decode(json.loads(question.read_text())["locked"], validate=True)
    except OSError as error:
        raise Problem(f"The question can't be read: {error.strerror}") from None
    except (ValueError, KeyError, TypeError):
        raise Problem("That is not a question from the checker.") from None
    if not (WORK / "key.ctx").exists():
        raise Problem("Start with: valcon-gaming proof")
    (WORK / "locked").write_bytes(locked)
    tpm("startauthsession", "--policy-session", "-S", "session")
    try:
        tpm("policysecret", "-S", "session", "-c", "e")
        tpm("activatecredential", "-c", "key.ctx", "-C", "chip.ctx", "-i", "locked", "-o", "number", "-P", "session:session")
    finally:
        tpm("flushcontext", "session")
    number = (WORK / "number").read_bytes()
    tpm("quote", "-c", "key.ctx", "-l", PCRS, "-q", number.hex(), "-m", "signed", "-s", "signature", "-f", "plain", "-g", "sha256")
    # The first four bytes of a firmware variable say how it is stored.
    keys = KEYS.read_bytes()[4:] if KEYS.exists() else b""
    return {"signed": pack((WORK / "signed").read_bytes()), "signature": pack((WORK / "signature").read_bytes()),
            "log": pack(LOG.read_bytes()), "keys": pack(keys)}
