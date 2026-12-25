# Valcon OS

Valcon OS is a Linux-based operating system by CAZO NET, built with
[Buildroot](https://buildroot.org). The current version is 0.1.0-alpha, for x86_64.
It is tested only in QEMU virtual machines.

[DEVELOPMENT_STATUS.md](DEVELOPMENT_STATUS.md) lists what works and what is still open.

## Build and run

You need a Linux host with about 20 GB of free disk. `make deps` checks for the tools
and names any that are missing.

    make build         # fetches the pinned Buildroot, then builds everything
    make test          # boots the image in QEMU and checks it
    make run           # boots it for you to use; Ctrl-A X quits

Log in as `valcon` with the password `valcon`. Use `sudo` for administration; root
has no password login. This password is public, so change it before you expose the
system to any network.

`make run` discards disk changes on exit. To keep them, run
`VALCON_PERSIST=1 make run`.

The build and test scripts only write inside this directory. They never touch the
host's bootloader or disks.

## Layout

| Path | Contents |
| --- | --- |
| `VERSION` | The Valcon OS version, used for all branding |
| `upstream.env` | The pinned Buildroot version and commit |
| `external/` | Our Buildroot external tree: configuration, board files, packages |
| `scripts/` | Dependency check, Buildroot fetch, QEMU launch, reproducibility check |
| `tests/` | The boot test, with its last log and results in `tests/results/` |
| `docs/` | Design notes |
| `desktop/` | The separate Debian-based desktop preview |
| `cli/` | The `valcon` command: scans a domain through a CAZO server |
| `packaging/` | [Updates between images](packaging/README.md): builds the packages that bring them, and collects the image's source code |
| `core/`, `ui/`, `runtime/` | Reserved, not implemented yet |

Buildroot is fetched into `upstream/` and is never modified or committed here.

## Check a download

Every Valcon download comes with a list of checksums and a signature. The signature is made
with Valcon's archive signing key, so you can tell that a download really comes from CAZO,
even if someone takes over the website. The key's fingerprint is:

```
EAE5 9066 814E 8F90 3B6D  C82A 115A 75FF 920E 3C6E
```

The download page explains the steps. Check this fingerprint against the one the website
shows as well, because this repository and the website are two separate places: a forger
would have to change both. The private half of the key is never in this repository, on the
server, or in a chat.

## Licenses

Each upstream component keeps its own license. `make legal-info` collects the license
texts and sources in `output/legal-info/`.

Valcon OS's own code, artwork and documentation in this repository are free software: you can
redistribute and modify them under the terms of version 3 of the GNU General Public License,
in [`LICENSE`](LICENSE). They come without any warranty. Copyright 2026 CAZO NET.

CAZO's website and update server are not part of the operating system. They are in a private
repository, and CAZO NET keeps all rights to them, also to the older copies of `server/` in
this repository's history.

These files are by others and keep their own licenses:

- `desktop/desktops/kde/includes/usr/share/valcon/krohnkite-LICENSE`: the MIT license of
  Krohnkite, which the build downloads.
- `desktop/desktops/kde/ksvg/*.patch`: changes to KDE's KSvg, under its license, the LGPL 2 or later.
- `desktop/desktops/kde/kpipewire/*.patch`: a change to KDE's KPipeWire, under its license, the LGPL 2.1 or 3.
- `desktop/desktops/kde/apps/*/window.patch`: changes to KDE's programs, each under the license of its program.
- `desktop/gaming/includes/usr/share/valcon-gaming/anticheat-games.json`: made from the list of Are We Anti-Cheat Yet, under its
  license, the MIT license (`anticheat-games-LICENSE` beside it).
- `desktop/settings/kdeconnect/*.patch`: changes to KDE Connect, under its license, the GPL 2 or 3.
- `desktop/recon/x11/*.patch`: changes to xwayland-satellite, under its license, the MPL 2.0.
- `desktop/desktops/kde/icons/brands/`: the official icons of programs by others, listed there with their
  licenses. They belong to their makers, and the GPL does not cover them. In an installed Valcon the
  notices are in `/usr/share/doc/valcon/copyright`; the license texts that Debian does not have are beside it.
- `desktop/tests/results/`: screenshots, which also show programs and icons by others.

The license does not give permission to use the names CAZO and Valcon or their logos as
trademarks. A changed version that you publish needs its own name and logo.
