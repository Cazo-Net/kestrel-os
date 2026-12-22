# Valcon OS desktop preview

A Debian 13 live image with a Valcon-themed KDE Plasma desktop. It is a preview: it
has no security tools, no CAZO engines and no installer, and it is tested only in QEMU.
It is built separately from the Buildroot image in the rest of this repository.

## Build

You need root, about 12 GB of free disk, `debootstrap` and `debian-archive-keyring`.
`sudo` is used only to make a build chroot; everything is written to `output-desktop/`.

    sudo ./build.sh
    ./run-qemu.sh            # boot the result in a virtual machine

The live session logs in as `valcon` by itself. The password is `valcon`, which you need
at the lock screen. It is public, so do not expose the preview to a network you don't trust.

## Customize it

Open **Valcon Customize** (`Meta+C`; Meta is the Windows key) or use `valcon-desktop` in
a terminal. Both change only your own settings, need no administrator rights, and can be
undone with `valcon-desktop reset`.

    valcon-desktop theme forest      # dark, light, arctic, forest, violet, crimson
    valcon-desktop tiling on         # arrange windows side by side (Meta+T)
    valcon-desktop shortcuts         # list the shortcuts

A theme changes the wallpaper, colors and terminal together. Any shortcut can be
changed in System Settings, which Valcon Customize opens for you.

## Test

    python3 tests/desktop_test.py                                # BIOS
    python3 tests/desktop_test.py --uefi /usr/share/ovmf/OVMF.fd # UEFI

It boots the ISO, checks the desktop over a serial console and saves the results, the
serial log and screenshots of the virtual display in `tests/results/`.

## Change it

| Path | Contents |
| --- | --- |
| `common/` | Packages, files and hooks that any desktop needs |
| `desktops/kde/` | Everything specific to KDE Plasma |
| `desktops/kde/themes/` | One file of colors per theme, and the panel layout |
| `desktops/kde/downloads.txt` | Files fetched from outside Debian, with their checksums |
| `bootloader/` | Boot menu and its theme |
| `art/` | Logo and icons, as SVG |

To add a theme, copy a file in `desktops/kde/themes/`, change its name and colors, and
build again.

To try another desktop, add `desktops/<name>/` with a `packages.list` and run
`sudo DESKTOP=<name> ./build.sh`.

## Known gaps

- Konsole drops the logo from its greeting when the window is resized.
- Versions are not pinned: each build takes the current Debian 13 packages.
- Firmware for physical hardware is not included.
- The boot screen shows only at startup; there is no shutdown screen.
- The splash screen after login can time out in a virtual machine without KVM.
