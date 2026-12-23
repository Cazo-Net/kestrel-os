# Check how a Valcon computer was started

For a game studio, or anyone who runs a server that only untouched computers may use. `check-start` accepts a
computer only if its security chip (TPM 2.0) signs that it was started in Valcon's locked way. It believes nothing
else that the computer says. No studio uses it today.

It needs `python3-cryptography` and `tpm2-tools`, and runs on the studio's side.

## The two rounds

```sh
# On the player's computer, started with "Valcon OS for games with strict anti-cheat":
sudo valcon-gaming proof > hello.json
# The studio. makers/ holds the certificates (PEM) of the chip makers that it trusts:
./check-start ask hello.json --makers makers/ --keep secret.json > question.json
# The player's computer:
sudo valcon-gaming proof --answer question.json > answer.json
# The studio:
./check-start check answer.json --keep secret.json
```

The question is a random number that only that chip can open, so an old answer or one from another computer
doesn't count. `check` ends with 0 and `ACCEPTED`, or with 1, `REFUSED` and the reason.

## What it proves

- A real chip signed the record just now.
- Secure Boot is on, and the firmware holds only keys from [accepted.json](accepted.json).
- Nobody added a key of their own to the boot loader.
- The boot loader and Linux are the ones that Debian signed, by checksum.
- Linux was locked from its first moment, with the options that
  [Epic asks for on Debian](https://www.easy.ac/support/articles#linux-setup), and no others than Valcon's own.

## What it doesn't prove

- **Which programs run.** It shows that the kernel is protected, not that no cheat runs beside the game. That
  stays the work of an anti-cheat.
- **The initial files (initrd).** Each computer makes its own, so there is no common checksum for them.
- **That nothing has a weakness.** With physical access and enough effort, a chip or a firmware can be fooled. This is
  strong evidence, not a guarantee.

It also refuses honest computers: with NVIDIA's driver, whose key is made on the computer; with a chip that doesn't store
its maker's certificate; and with a firmware that holds a computer maker's own keys, until those are on the list.

**Privacy:** the chip's certificate is the same for as long as the computer lives, so it can be used to recognise it.
The record also names the computer's disks. `valcon-gaming proof` only prints; a game has to ask before it sends that.

## The list of accepted files

```sh
./make-accepted --key NAME=certificate.der ... shim-signed_*.deb grub-efi-amd64-signed_*.deb linux-*.deb > accepted.json
```

It has to be made again for each new boot loader or kernel. The one here fits Linux 6.12.122 and
7.3.4. Only a start with 6.12.122 was tried.

## Tests

`python3 test_check_start.py` runs in a second. `example.json` is the record of a real start of Valcon in QEMU, with
Secure Boot and a virtual chip (swtpm); its "maker" is a test one, so it is worth nothing elsewhere.
