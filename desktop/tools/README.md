# Attack surface tools

The tools that Valcon OS adds to the Debian desktop: one good tool for each job, not every
tool that exists. [`tools.list`](tools.list) is the full list, with the version, checksum,
licence and purpose of each. In the running system, `valcon-tools` prints it, and the
application menu groups the tools by stage.

Use them only on systems that you have written permission to test.

## Build

Build the packages in a clean Debian 13 container, then add them to the desktop image:

    mkdir -p ../../output-desktop/tools
    docker run --rm -v "$PWD/../..:/src:ro" -v "$PWD/../../output-desktop/tools:/out" \
        -v valcon-tools-cache:/var/cache/valcon-tools \
        debian:trixie /src/desktop/tools/build-packages.sh /out
    sudo TOOLS=1 ../build.sh

`build-packages.sh /out TOOL...` rebuilds only the tools you name.

Each download is checked against a pin in `tools.list`: a Go module checksum, a git commit
or a SHA-256. The tools marked `debian` come from Debian, which signs them; their versions
follow Debian's updates, and `tools.list` records the ones last tested.

## Test

    valcon-tools test                            # in the running system
    ../tests/tools_test.py                       # boots the image in QEMU and runs it there

It runs each tool against a small weak web site on the same machine, so it needs no network.
Amass and Subfinder only query public sources, so the test only shows that they start.

Without KVM, the QEMU test takes about 45 minutes. In that slow, emulated machine Java has
crashed in some runs, so ZAP can fail there and then pass when you run the test again.

## Good to know

- **Nuclei** uses the packaged checks. `/usr/bin/nuclei` says how to use newer ones. By
  default it also uses public servers (`oast.*`) to detect hidden callbacks, so a client's
  host names can reach them. Add `-no-interactsh` to prevent that.
- **Naabu** needs `sudo` for its faster SYN scan. Without it, it uses normal connections.
- **BloodHound** starts with `bloodhound`, and `bloodhound stop` stops it. It listens on this
  machine only. It analyses data that SharpHound collects on a Windows computer in the
  client's network; download SharpHound from its web page.
- **Maltego** is not included, because its licence does not allow others to distribute it. The
  menu entry opens the official download page.

## Licences

Each package puts the licences of its program and libraries in `/usr/share/doc/valcon-TOOL/`.

- **GPL and copyleft parts.** Whoever gives out an image must also offer the source code.
  `build-packages.sh` saves it in `sources/` for the GPL programs it compiles. For Debian's
  packages, use Debian's source packages of the same versions. SharpHound is GPL and is
  included as its maker's binary, so its source has to be offered too.
- **Not ready for a public release.** Other parts also need their source offered, and it is not
  collected yet: a GPL library in Nuclei and one in BloodHound, MPL libraries in several Go
  tools, and the LGPL, MPL and GPL parts of ZAP and Metasploit.
- **sqlmap.** Its authors count a program that runs sqlmap and reads its results as a derived
  work, and a proprietary installer that contains it. A closed-source program must not
  drive it without a commercial licence.
- **Left out for their licence:** Nmap (the same rule as sqlmap), WPScan (not free in a commercial
  product), and Nikto (its database may only be distributed in the official package).
