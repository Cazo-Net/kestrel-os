#!/usr/bin/env python3
"""Try check-start on the record of a real start (example.json, from Valcon in QEMU with a virtual security chip), and on
changed ones. Those are signed again by a stand-in for the chip, so each has to be refused for what it says."""
import base64
import copy
import importlib.machinery
import importlib.util
import json
import pathlib
import struct
import unittest

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

HERE = pathlib.Path(__file__).parent
loader = importlib.machinery.SourceFileLoader("check_start", str(HERE / "check-start"))
tool = importlib.util.module_from_spec(importlib.util.spec_from_loader("check_start", loader))
loader.exec_module(tool)

EXAMPLE = json.loads((HERE / "example.json").read_text())
ACCEPTED = EXAMPLE["accepted"]
KEY = rsa.generate_private_key(65537, 2048)
NUMBER = b"n" * 32


def pack(data):
    return base64.b64encode(data).decode()


def sized(data):
    return struct.pack(">H", len(data)) + data


def public(attributes=0x50072):
    return sized(struct.pack(">HHI", 1, 11, attributes) + sized(b"") + struct.pack(">HHHHI", 16, 20, 11, 2048, 0)
                 + sized(KEY.public_key().public_numbers().n.to_bytes(256, "big")))


def message(lines, number=NUMBER, pcrs=tool.PCRS):
    chosen = sum(1 << pcr for pcr in pcrs).to_bytes(3, "little")
    return (b"\xffTCG\x80\x18" + sized(b"name") + sized(number) + bytes(25) + struct.pack(">IHB", 1, 11, 3) + chosen
            + sized(tool.replay(lines)))


def record(lines, keys, said=None):
    """An answer that a chip would sign after a start like this."""
    text = b"Spec ID Event03\0"
    log = struct.pack("<II20sI", 0, 3, b"", len(text)) + text
    for register, kind, checksum, event in lines:
        log += struct.pack("<IIIH", register, kind, 1, tool.SHA256) + checksum + struct.pack("<I", len(event)) + event
    said = said or message(lines)
    return {"signed": pack(said), "signature": pack(KEY.sign(said, padding.PKCS1v15(), hashes.SHA256())),
            "log": pack(log), "keys": pack(keys)}


class Checker(unittest.TestCase):
    def setUp(self):
        self.lines = list(tool.events(base64.b64decode(EXAMPLE["answer"]["log"])))
        self.keys = base64.b64decode(EXAMPLE["answer"]["keys"])

    def verdict(self, answer=None, question=None, accepted=ACCEPTED):
        answer = answer or record(self.lines, self.keys)
        return list(tool.check(answer, question or {"number": pack(NUMBER), "key": pack(public())}, accepted))

    def refused(self, reason, *args, **more):
        with self.assertRaisesRegex(tool.Refused, reason):
            self.verdict(*args, **more)

    def where(self, register, find):
        return next(i for i, line in enumerate(self.lines) if line[0] == register and find in line[3])

    def change(self, register, find, old, new):
        """Another text in the log, with the right checksum for it."""
        i = self.where(register, find)
        text = self.lines[i][3].replace(old, new)
        said = text.rstrip(b"\0").partition(b": ")[2] if register == 8 else text
        self.lines[i] = (register, self.lines[i][1], tool.sha256(said), text)

    def add(self, register, text, checksum=None, kind=0xD):
        self.lines.append((register, kind, checksum or tool.sha256(text), text))

    def test_the_real_record_is_accepted(self):
        self.assertEqual(len(self.verdict(EXAMPLE["answer"], EXAMPLE["question"])), 5)

    def test_the_stand_in_signs_like_the_chip(self):
        self.assertEqual(len(self.verdict()), 5)

    def test_an_answer_counts_only_for_its_own_question(self):
        self.refused("another question", EXAMPLE["answer"], {**EXAMPLE["question"], "number": pack(NUMBER)})

    def test_another_key_or_a_changed_message(self):
        self.refused("signature is wrong", EXAMPLE["answer"], {**EXAMPLE["question"], "key": pack(public())})
        answer = copy.deepcopy(EXAMPLE["answer"])
        answer["signed"] = pack(base64.b64decode(answer["signed"])[:-1] + b"x")
        self.refused("signature is wrong", answer, EXAMPLE["question"])

    def test_a_key_that_could_sign_anything(self):
        self.refused("inside the chip", question={"number": pack(NUMBER), "key": pack(public(0x40072))})  # not restricted
        self.refused("inside the chip", question={"number": pack(NUMBER), "key": pack(public(0x50070))})  # can be moved

    def test_a_log_that_the_chip_did_not_sign(self):
        self.refused("log was changed", record(self.lines[:-1], self.keys, message(self.lines)))

    def test_a_record_that_leaves_something_out(self):
        self.refused("leaves out", record(self.lines, self.keys, message(self.lines, pcrs=tool.PCRS[:-1])))

    def test_a_cut_log(self):
        answer = record(self.lines, self.keys)
        answer["log"] = pack(base64.b64decode(answer["log"])[:-3])
        self.refused("cut short", answer)

    def test_secure_boot_is_off(self):
        self.change(7, "SecureBoot".encode("utf-16-le"), b"t\0\1", b"t\0\0")
        self.refused("Secure Boot is off")

    def test_secure_boot_off_and_claimed_later(self):
        honest = self.lines[self.where(7, "SecureBoot".encode("utf-16-le"))][3]
        self.change(7, "SecureBoot".encode("utf-16-le"), b"t\0\1", b"t\0\0")
        i = self.where(7, "SecureBoot".encode("utf-16-le"))
        self.lines[i] = (7, 0x5, *self.lines[i][2:])
        self.add(7, honest, kind=0x80000001)
        self.refused("Secure Boot is off")

    def test_a_key_of_ones_own_in_the_firmware(self):
        self.refused("The firmware has a key", accepted={**ACCEPTED, "keys": dict(list(ACCEPTED["keys"].items())[1:])})

    def test_a_key_of_ones_own_in_the_boot_loader(self):
        more = self.keys + self.keys[:-1] + b"x"
        i = self.where(14, b"MokList\0")
        self.lines[i] = (14, 0xD, tool.sha256(more), b"MokList\0")
        self.refused("doesn't fit the record")
        self.keys = more
        self.refused("The computer has a key")

    def test_checks_in_the_boot_loader_are_off(self):
        self.add(14, b"MokSBState\0", tool.sha256(b"\1"))
        self.refused("boot loader are off")

    def test_an_unknown_program_whatever_the_log_calls_it(self):
        for text, kind in ((b"path", 0x80000003), (b"anything", 0x80000007), (b"Calling EFI Application from Boot Option", 0x80000007)):
            with self.subTest(text):
                lines = list(self.lines)
                self.add(4, text, tool.sha256(b"another program"), kind)
                self.refused("not on the list")
                self.lines = lines

    def test_a_program_that_calls_its_own_content_a_note(self):
        self.add(4, b"content of a program", kind=0x80000007)
        self.refused("not on the list")

    def test_a_second_linux(self):
        self.add(4, b"path", next(line[2] for line in reversed(self.lines) if line[0] == 4 and line[1] == 0x80000003), 0x80000003)
        self.refused("another way")

    def test_the_usual_start_is_not_the_locked_one(self):
        self.change(8, b"grub_cmd: linux ", b"lockdown=integrity ", b"")
        self.refused("not the locked start. Missing: lockdown=integrity")

    def test_an_option_that_weakens_it(self):
        self.change(8, b"grub_cmd: linux ", b" quiet", b" quiet init=/bin/sh")
        self.refused("other options: init=/bin/sh")

    def test_the_locked_start_claimed_after_another(self):
        honest = self.lines[self.where(8, b"grub_cmd: linux ")][3]
        self.change(8, b"grub_cmd: linux ", b"lockdown=integrity ", b"")
        text = honest.rstrip(b"\0").partition(b": ")[2]
        self.add(8, honest, tool.sha256(text))
        self.refused("another way")

    def test_a_command_under_another_name(self):
        i = self.where(8, b"grub_cmd: linux ")
        self.lines[i] = (*self.lines[i][:3], b"grub_cmd: set timeout=5\0")
        self.refused("doesn't fit its own checksums")

    def test_a_chip_of_an_unknown_maker(self):
        makers = [tool.x509.load_pem_x509_certificate(cert.encode()) for cert in EXAMPLE["makers"]]
        chip = base64.b64decode(EXAMPLE["hello"]["chip"])
        self.assertEqual(tool.chip_key(chip, makers).key_size, 2048)
        self.assertEqual(tool.chip_key(chip + bytes(40), makers).key_size, 2048)  # as some chips store it
        for trusted in ([], makers[:1]):
            with self.assertRaisesRegex(tool.Refused, "not from a maker"):
                tool.chip_key(chip, trusted if not trusted or trusted[0].issuer != trusted[0].subject else [])
        with self.assertRaisesRegex(tool.Refused, "can't be read"):
            tool.chip_key(b"\x30\x82\0\5nonsense", makers)


if __name__ == "__main__":
    unittest.main()
