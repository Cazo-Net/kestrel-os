# Valcon OS development status

x86_64. Last updated 25 December 2026.

Version 0.2.0 is being prepared. The `VERSION` file still says 0.1.0-alpha, and every stored
test result is from an image of 0.1.0-alpha.

**This repository holds no result from a physical computer.** The website and the assistant's handbook say that
Valcon has been installed on one real laptop. Which one, and what worked on it, is not written down anywhere, so
nothing here counts it as a test. All tests ran in virtual machines, almost all in QEMU without hardware acceleration, or in containers.

The project was called Kestrel OS until 22 December 2026.

This file has two parts. The first is about the desktop in [`desktop/`](desktop/README.md), which is
Valcon OS as people use it. The second is about the small Buildroot system, which is built and
tested apart from it. No result of one applies to the other.

## The desktop

A Debian 13 live image with KDE Plasma in Valcon's look, an installer, and ready-made machines
for VMware and VirtualBox. [`desktop/README.md`](desktop/README.md) describes it.

| Part | State |
| --- | --- |
| Look | "Plume" since 25 December 2026: one bar at the bottom in three pieces, and a Start menu. The other themes stay |
| Kernel | The newer Linux from Debian's backports, 7.3 in the image of 24 December 2026, with Debian 13's 6.12 beside it in the start menu |
| Installer | Calamares with Valcon's settings: a whole disk, beside Windows, or manual partitioning; encryption is the owner's choice |
| Updates | Debian's security updates install by themselves. Valcon's own files come as packages such as `valcon-system` ([`packaging/`](packaging/README.md)), offered in Settings. Three such updates came out for 0.1.0-alpha on 24 and 25 December 2026. They can't lead to 0.2.0: that needs a new installation |
| Going back | An update can be undone ([`desktop/undo/`](desktop/undo/README.md)) |
| Repeatable builds | With `SNAPSHOT` and `PICTURES`, two builds of one commit give the same image, byte for byte, says `desktop/README.md`. `desktop/tests/compare_images.py` compares two images. [Pull request 183](https://github.com/Cazo-Net/valcon-os/pull/183) reports it for one commit, `0677424c`, built twice on one machine with all parts. No result is stored here, and none exists for a later commit or a second machine |
| Sources | `packaging/collect-sources.py` collects the source code of everything in an image |
| Continuous integration | GitHub runs `tests/checks/run.py` for every pull request, for `main` and once a week (`.github/workflows/tests.yml`). These are the tests that need no virtual machine. The image is not built or started there |

### Tested in virtual machines

The image is built by hand and started in QEMU with the tests in `desktop/tests/`
([docs/testing.md](docs/testing.md)). Their stored results are in `desktop/tests/results/` and the
folders beside it. Those that say how they ran name QEMU without KVM.

- The live desktop, with BIOS (`desktop_test.py`), and what a user can change about the look
  (`customize_test.py`).
- Installing on an empty virtual disk with BIOS and with Secure Boot, with encryption, beside a
  stand-in for Windows, and into free space beside a stand-in locked with BitLocker's marks
  (`install_test.py`). No real Windows was used.
- Updating, going back to before the update, and repairing a broken system from the start menu
  (`install_test.py`, `undo_test.py`).
- The ready-made machines for VMware and VirtualBox (`vm_test.py`). Their disks were started in QEMU,
  with the kinds of disk and network devices that those programs use. QEMU can't show that VMware and
  VirtualBox accept the machines' settings, and it can't test their graphics. No result from VMware or
  VirtualBox themselves is stored here.
- The disk for an external SSD, on a virtual USB port with Secure Boot (`ssd_test.py`).
- Valcon's apps, Settings, the welcome tour, the first-start setup, USB Storage, Valcon
  Inspector, crash recovery, security mode, the gaming add-on and the testing tools, each with a test
  of its own in `desktop/tests/`.

Limits of these results:

- The stored results and screenshots were recorded on 24 December 2026 or earlier, before the look
  Plume. No results with Plume are stored.
- Not every stored result is a full pass: three of the stored files hold one or two failed checks.
- They were run by hand, on different builds. The file names of the images in the results differ.

### Not tested

No result from a real computer is stored here. So none of these counts as tested:

- A physical desktop computer or laptop, with its firmware, sleep, battery, backlight and touchpad.
- A graphics card, NVIDIA's driver on a card, or a game that needs one.
- Wi-Fi, Bluetooth, sound through real speakers and a real microphone, a camera's picture.
- A printer or a scanner. Older printers were tried with a pretended USB printer only.
- A fingerprint reader, a gaming mouse, a game controller: only pretended ones.
- A real phone with the phone link, an iPhone, a foldable laptop or a tablet.
- A physical USB stick with USB Storage, and a physical external SSD.
- Installing beside a real Windows.
- Starting the ready-made machines in VirtualBox. The assistant's handbook says that the VMware machine
  has run in VMware itself, for a first short time. The repository holds no result of that.

[docs/decisions.md](docs/decisions.md) lists what is decided for 0.2.0, and what is still open.

`desktop/README.md` has the full list under "Known gaps", and the README of each part names its own.

## The Buildroot system

**The image compiles from clean, boots in QEMU, and passes all 14 boot checks.** It has
not been run on physical hardware. The results below are from the renamed image, except the
reproducibility check, which ran just before the rename.

### Versions

| Component | Version |
| --- | --- |
| Buildroot | 2025.02.21, commit `6b6878cd7492cbe4aa0850b649a07599569022c0` |
| Linux | 6.12.119 |
| C library | glibc 2.41 |
| Compiler | GCC 13.4.0 |
| BusyBox | 1.37.0 |
| Python | 3.12.16 |
| sudo | 1.9.17p2 |

### Verified

The evidence is in `tests/results/`.

| Requirement | Result |
| --- | --- |
| Compilation | Succeeds in about 41 minutes on 4 CPUs |
| Kernel boot | Login prompt 10 seconds after start, without hardware acceleration |
| Identity at boot | Name, version, vendor and architecture shown on the console |
| Root filesystem | ext4, mounted read-write, 27 MB used |
| Terminal | Serial login as the non-root user `valcon` |
| Python | Runs, and imports standard modules |
| Network | `eth0` gets an address by DHCP, and the gateway answers |
| Memory | 33 MiB in use of 486 MiB |
| Reboot and shutdown | Both complete cleanly, with the root filesystem remounted read-only |
| Reproducible build | `bzImage` and `rootfs.ext2` had the same SHA-256 in two clean builds, before the rename |
| License collection | `make legal-info` completes |

### Limits and open work

- The login password is public and the same in every image. Change it before any use
  outside a test VM.
- The login prompt on the QEMU graphical window is configured but not tested. Only the
  serial console is.
- Network tests reach QEMU's virtual gateway only, not the internet. Python has no SSL
  module, so it cannot open HTTPS connections.
- Reproducibility has not been rechecked since the rename. The check used one machine and
  one path. The first of the two builds was run separately, then compared with
  `scripts/check-reproducible.sh --reuse`.
- There is no bootloader or installer. QEMU loads the kernel directly.
- GitHub does not build or start this image. Its tests are the ones that need no virtual machine.
- `core/`, `ui/` and `runtime/` are empty placeholders.
- `cli/` holds the `valcon` command, which controls the whole system from the terminal (cli/README.md).
  Its `scan` has only been tested against a fake local server, not with a live CAZO server.
- `make legal-info` does not save the Buildroot source itself. Include it, at the pinned
  commit, when you distribute images.
