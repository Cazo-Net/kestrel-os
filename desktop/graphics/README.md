# Graphics

Shows the graphics cards in the computer and gets what they need for games and 3D. The image
contains only this tool, the **Graphics** window and its menu entry. Nothing below is on the
computer until its owner chooses it, and each part can be removed again.

    valcon-graphics status                  # the cards, their drivers, and what draws the desktop
    sudo valcon-graphics install nvidia     # or nvidia-580, mesa, amd, hardware
    sudo valcon-graphics remove nvidia
    valcon-graphics install blender         # without sudo, for one user

**Valcon Gaming** installs the right driver by itself. See [../gaming/README.md](../gaming/README.md).

## Which card gets what

| Card | For games | For Blender's final renders |
| --- | --- | --- |
| NVIDIA GTX 16, RTX 20 and newer | `nvidia`, NVIDIA's current driver | The same driver |
| NVIDIA GTX 750 to GTX 1080, TITAN V | `nvidia-580`, which NVIDIA keeps for these cards | The same driver |
| NVIDIA GTX 700 series and older, except the GTX 750 | Only the free driver. NVIDIA no longer looks after one | The processor |
| AMD with the `amdgpu` driver | `mesa`, newer free drivers | `amd`, from RDNA (RX 5000) on |
| AMD with the `radeon` driver, about 2012 to 2015 | Too slow for most new games | The processor |
| Intel | `mesa`, newer free drivers | The processor. Debian 13 lacks the runtime that Blender needs |

A computer with two kinds of cards, such as a laptop with Intel and NVIDIA, gets both drivers.
The window reads the cards from the PCI bus. For NVIDIA it goes by the device number:
NVIDIA's own lists of supported cards agree with the limits in `cards.py`.

The free drivers also need a kernel that knows the card. Valcon has Debian's 6.12, which knows
NVIDIA's cards up to the RTX 40 series, AMD's up to the RX 9000 series and Intel's up to the Arc
B580. A newer card gets a [basic picture](#a-card-without-a-driver). For NVIDIA's RTX 50 series that
is enough to get NVIDIA's own driver, which runs it. For a newer card from AMD or Intel there is
`hardware`.

## Newer Linux for new hardware

`hardware` takes these from Debian's backports, and nothing else:

| Part | Valcon's own | With `hardware` (December 2026) |
| --- | --- | --- |
| Kernel | 6.12 | 7.3 |
| Firmware for graphics, Wi-Fi, sound | April 2025 | October 2026 |
| Mesa, which draws the desktop | 25.0 | 26.1 |

It is for a computer that is newer than Valcon, and also for Wi-Fi, sound or sleep that don't work on a
new laptop. It is always the owner's choice. The window recommends it when an AMD or Intel card has no driver.
The Vulkan drivers for games stay a part of their own, `mesa`.

There are three ways back:

- The 6.12 kernel stays. The start menu (F4) gets the entry **Valcon OS with the standard Linux**.
  Debian's updates for 6.12 don't arrive while the newer kernel is here, so use it only to get back.
- **Remove** in the window puts Debian 13's kernel, firmware and Mesa back, in their newest version. It first installs the
  kernel that starts next, and only then takes the other one away. It needs the internet.
- Undo for updates keeps the system from before the change, so **Go back** works without the internet.

NVIDIA's drivers are built for the new kernel too, whichever comes first. If that fails, nothing is changed.

## A card without a driver

Without a driver, a card only shows the picture that the computer's firmware set up: one display, one
resolution, and the processor draws everything. The desktop's window manager can't draw on that, but
the older display server X.Org can. Before the login screen, `valcon-basic-picture.service` looks
whether the firmware's picture is still there. If so, no driver has taken over the card with the display,
and the desktop runs in one window of X.Org that fills the screen. A second card with a driver, such as the
processor's own graphics, only counts if a display is connected to it. A message after the login says
why the screen is slow and opens **Graphics**. The computer doesn't go to sleep then, because only a
driver can turn a card on again. This happens

- on a card that is newer than the kernel,
- when Secure Boot refuses NVIDIA's driver, or when that driver can't be built for a new kernel,
- after choosing **Valcon OS (if the screen stays black)** in the start menu, which leaves all graphics
  drivers out. The live image has the same entry.

As on every desktop with X.Org, a program can then read what the same user types in other windows. The
normal desktop doesn't allow that.

## Where it comes from, and what it means

| Part | Source | Size | Good to know |
| --- | --- | --- | --- |
| `nvidia` | NVIDIA's package source for Debian 13, limited to the driver by a pin | 450 MB to download, 1.6 GB on disk | Updates come with the others. Mostly closed source |
| `nvidia-580` | Files on NVIDIA's site, compared with the SHA-256 checksums in `nvidia-580.list` | 390 MB to download | **No updates of its own**, see below. Closed source |
| `mesa` | Debian's backports, limited to the Vulkan drivers | 20 MB to download, twice that with Steam | Debian's security team does not look after backports. The desktop keeps its own drivers |
| `hardware` | Debian's backports, limited to the kernel, firmware and Mesa by a pin | 400 MB to download | Debian's security team does not look after backports |
| `amd` | AMD's package source for ROCm, limited to its runtime | 230 MB to download, 1.2 GB on disk | Whoever is at the screen may use the card for computing |
| `blender` | blender.org, compared with its checksum file | 384 MB to download, 1.2 GB on disk | In the user's home folder. **Update** in the window gets a newer one |

NVIDIA's packages also bring `nvidia-modprobe`, a small program that runs as root for every user.

Both NVIDIA drivers are built on the computer, now and after each kernel update. That needs a
compiler. The build is signed with a key that is made the first time, in `/var/lib/dkms`.

### Secure Boot

If the computer uses Secure Boot, it accepts the driver only after its owner has approved
that key once, at the blue screen of the next start. The window shows the steps and a code.
Someone who gets administrator rights could use the key to load their own code into the
kernel, so removing the driver deletes it. The approval itself stays in the computer's
firmware until `mokutil --delete` takes it back.

Games with a strict anti-cheat refuse a key like that. [`signing/`](signing/README.md) has the tools for a driver
that is signed in advance with one key of Valcon's own. Valcon doesn't use it yet.

### NVIDIA 580

NVIDIA publishes this driver for Debian 12 only, and signs that package source in a way that
Debian 13 refuses. So there is no package source for it. `nvidia-580.list` names every file with
its checksum. NVIDIA fixes security problems in this driver now and then, and those fixes
reach a computer only with an update of Valcon. To make the list again:

    graphics/pin-nvidia-580.py > graphics/includes/usr/share/valcon-graphics/nvidia-580.list

This driver refuses to sleep unless its own services tell it first, and NVIDIA's packages leave those
off. `nvidia-580-sleep.conf` turns them on. The newer driver doesn't need them.

## When something goes wrong

If a driver can't be downloaded or built, everything that was added is removed again. An
install or a removal that is cut short, such as by a power failure, is cleaned up by the next
install or by `valcon-graphics remove`. The live image refuses drivers, because it would lose
them at shutdown.

If the display stays black with NVIDIA's driver, restart, tap F4 until the start menu shows,
and choose **Valcon OS (if the screen stays black)**. From there, open **Graphics** and remove
NVIDIA's driver. `hardware` adds an entry of its own, see above.

## Test

    ../tests/containers.py graphics

This installs and removes every part for real, in throwaway containers, and compares the
system before and after. It also uses the window like a person would, with a script in place of
the commands behind it. Containers have no graphics card. So this shows that the drivers are
built, signed and complete, not that a card works with them.

    ../tests/basic_picture_test.py --iso ISO

This starts the image in QEMU on graphics cards without a driver: a new one, one whose driver was left
out in the start menu, and one next to a second card, with the display on either of them.
