# Valcon Lab

A small system that runs Windows and Linux apps side by side, to try the idea out before any of it goes into Valcon.
It starts from an ISO or in VMware, shows a home screen with both kinds of apps, and opens whatever you give it.

It is an early test. Don't use it for real work, passwords or client data: its user may do everything without a password.

## How it works

There is no new kernel. Linux runs the machine and the Linux apps. [Wine](https://www.winehq.org/) gives Windows apps the
functions they expect from Windows. A small layer, "the switch", sits between the two and the user.

| Part | What it does |
| --- | --- |
| `switch.py` (command `valcon-open`) | Reads the first bytes of a file, not its name. Picks the Windows or the Linux side, starts the app, and tries another Windows version if it ends with an error before it shows a window. Remembers what worked, by the file's content. |
| `grow.py` | Fetches what an app lacks, once: .NET for Windows apps, and missing libraries for Linux apps from Debian. |
| `menu.py` | Puts Windows apps that an installer added on the home screen, with their own icons. |
| `home.py` | The home screen, "Add an app" and "What it learned". |
| `binfmt.d/windows.conf` | Tells the Linux kernel to hand every Windows program to the switch, so `./app.exe` works in a terminal too. |

What it learned is a plain file, `~/.local/share/valcon-lab/apps.json`. Nothing is sent anywhere.

`valcon-open --look FILE` says what a file is without opening it.

## Build

On Debian or Ubuntu, with the programs that the top of `build.sh` names:

    sudo ./build.sh OUTPUT_DIR

This writes `Valcon-Lab.iso` and `Valcon-Lab-VMware.zip`. The zip holds the ISO, an empty virtual disk that keeps apps
and files, and the settings of the virtual machine. Unpack it and open `Valcon-Lab.vmx`.
From the ISO alone, everything is forgotten when the machine turns off.

## Test

    python3 tests/test_switch.py

needs only Python. It makes small files of each kind and checks what the switch says about them.

## What it can't do

- Games with a strict anti-cheat, such as Valorant, Fortnite or Call of Duty. The switch says so and never hides
  from an anti-cheat.
- Windows drivers, and apps that bring one.
- Video inside Windows apps: those parts are left out to keep it small.
- 16-bit Windows apps, DOS programs, 32-bit Linux apps, and apps for ARM.
- Fast 3D in a virtual machine without graphics acceleration.
- Real computers: only the drivers for virtual machines are in it.
- Many large Windows programs, such as Adobe's or the newest Microsoft Office, don't work in Wine.
