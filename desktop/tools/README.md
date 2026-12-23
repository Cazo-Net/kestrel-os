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

## Security updates

Debian does not update the tools that we package ourselves, so CAZO has to. Before each
release, look for new versions of the tools, then for flaws in their libraries:

    docker run ... -e CHECK_FLAWS=1 ... build-packages.sh /out    # reports in /out/flaws/

- **Go tools:** [`go-updates.list`](go-updates.list) raises flawed libraries that a tool's
  own release still uses. The check needs `vuln.go.dev`; set `FLAWS_DB` to use a copy.
- **ZAP:** [`zap-addons.list`](zap-addons.list) replaces add-ons with newer ones.

What is left on 22 December 2026, without a fixed version from the makers:

- Nuclei and dnsx contain an old OpenPGP library (GO-2026-5932), through a GitHub library. Only its
  start-up code runs.
- ZAP's network add-on contains Netty 4.1.134, and some other add-ons contain old versions of
  Jackson, Guava and OGNL. We have not checked which of their flaws ZAP can reach.
- Metasploit's Ruby libraries have no published flaws. BloodHound's web page was built with
  tools that have some, but we found none in its server.

## Test

    valcon-tools test                            # in the running system
    ../tests/tools_test.py                       # boots the image in QEMU and runs it there

It runs each tool against a small weak web site on the same machine, so it needs no network.
Amass and Subfinder only query public sources, and BloodHound needs data to analyse, so this
test only shows that they start. The next one gives them a made-up company, in Docker
containers without a network, and checks the names and the attack path that they find:

    tests/sealed_test.sh ../../output-desktop/tools

Without KVM, the QEMU test takes about 45 minutes. In that slow, emulated machine Java has
crashed in some runs, so ZAP can fail there and then pass when you run the test again.

## Good to know

- **Nuclei** uses the packaged checks. `/usr/bin/nuclei` says how to use newer ones. To find
  hidden callbacks, Nuclei can use public servers (`oast.*`), which then see your client's host
  names. That is off here; `NUCLEI_CALLBACKS=1 nuclei ...` turns it on.
- **Amass** can leave a name out of a scan. In 18 runs against a small made-up company, 4 missed
  one of the names, and a second scan found it in 2 of the 3 cases where we tried that. Use
  Subfinder as well. `amass enum` prints only the domain; `amass subs -names -ip -d DOMAIN`
  lists what it found. It needs a network to start and otherwise gives up after a minute.
- **Naabu** needs `sudo` for its faster SYN scan. Without it, it uses normal connections.
- **BloodHound** starts with `bloodhound`, and `bloodhound stop` stops it. It listens on this
  machine only. It analyses data that SharpHound collects on a Windows computer in the
  client's network; download SharpHound from its web page.
  Its database came with a certificate key, so each copy of Valcon makes its own when it starts.
- **Maltego** is not included, because its licence does not allow others to distribute it. The
  menu entry opens the official download page.

## Licences

Each package puts the licences of its program and libraries in `/usr/share/doc/valcon-TOOL/`.

- **Source code.** Whoever gives out an image must also offer the source code of its GPL, LGPL
  and MPL parts. `build-packages.sh` saves the source of everything it compiles in `sources/`,
  with SharpHound's. [`packaging/collect-sources.py`](../../packaging/collect-sources.py) adds
  the rest: pass it that folder with `--add`.
- **sqlmap.** Its authors count a program that runs sqlmap and reads its results as a derived
  work, and a proprietary installer that contains it. A closed-source program must not
  drive it without a commercial licence.
- **Left out for their licence:** Nmap (the same rule as sqlmap), WPScan (not free in a commercial
  product), and Nikto (its database may only be distributed in the official package).
