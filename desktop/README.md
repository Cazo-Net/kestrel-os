# Valcon OS desktop preview

A Debian 13 live image with a Valcon-themed KDE Plasma desktop. It is a preview: it
has no CAZO engines and no installer, and it is tested only in QEMU.
It is built separately from the Buildroot image in the rest of this repository.

## Build

You need root, about 12 GB of free disk, `debootstrap` and `debian-archive-keyring`.
`sudo` is used only to make a build chroot; everything is written to `output-desktop/`.

    sudo ./build.sh
    ./run-qemu.sh            # boot the result in a virtual machine

The live session logs in as `valcon` by itself. The password is `valcon`, which you need
at the lock screen. It is public, so do not expose the preview to a network you don't trust.

## Attack surface tools

With `TOOLS=1`, the image also gets the tools in [`tools/`](tools/README.md), such as Amass,
Katana, Nuclei and Metasploit. Build their packages first; that page explains how. The ISO
grows from 1.1 GB to 2.0 GB, and the build needs about 25 GB of free disk in total.

## Test

    python3 tests/desktop_test.py                                # BIOS
    python3 tests/desktop_test.py --uefi /usr/share/ovmf/OVMF.fd # UEFI

It boots the ISO, checks the desktop over a serial console and saves the results, the
serial log and screenshots of the virtual display in `tests/results/`.

## Change it

| Path | Contents |
| --- | --- |
| `common/` | Packages, files and hooks that any desktop needs |
| `desktops/kde/` | Everything specific to KDE Plasma, including the Valcon theme |
| `bootloader/` | Boot menu and its theme |
| `art/` | Logo and wallpapers, as SVG |

To try another desktop, add `desktops/<name>/` with a `packages.list` and run
`sudo DESKTOP=<name> ./build.sh`.

## Known gaps

- Versions are not pinned: each build takes the current Debian 13 packages.
- Switching to the Valcon Light theme does not change the wallpaper; choose it separately.
- Firmware for physical hardware is not included.
- The boot screen shows only at startup; there is no shutdown screen.
- The splash screen after login can time out in a virtual machine without KVM.
