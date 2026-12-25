# Security mode

One switch that makes the whole computer stricter, at the price of some convenience. It is
for the days when a Valcon laptop holds client data on a network nobody trusts. It makes
attacks harder. It can't make a computer impossible to break into.

Open **Valcon Security**, or use a terminal:

    valcon-security info                  # what it changes and what stops working
    sudo valcon-security check            # which parts are really on, read from the system
    sudo valcon-security on
    sudo valcon-security off              # puts everything back
    sudo valcon-security skip usb         # leave one part out; "use usb" brings it back
    sudo valcon-security allow-usb 1-2    # allow a blocked device until it is unplugged

In the window, an administrator at the computer turns it on without a password. Turning it
off, leaving a part out or allowing a device always asks for one.

## What it changes

| Part | Change | What stops working |
| --- | --- | --- |
| `firewall` | Drops every new incoming and forwarded connection, on top of the everyday firewall | Reverse shells, callback listeners, file sharing, networks of virtual machines and containers |
| `usb` | USB devices that are plugged in later stay off until they are allowed | USB sticks, phones and adapters, until each is allowed |
| `lock` | The screen locks after 2 minutes and after sleep, whatever a user's own settings say | Watching a scan without touching the computer |
| `services` | Bluetooth, printing, discovery, SSH and file sharing are stopped and masked | Bluetooth devices, printing, remote login |
| `kernel` | Only root may debug programs; io_uring, kernel addresses and old terminal drivers are closed; programs that slow down the whole computer with split locks are held back | `gdb` and `strace` without `sudo`, performance tools. A few games crawl |
| `browser` | Firefox runs in bubblewrap with only its settings and Downloads, and a filtered message bus | Opening or uploading files from other folders in Firefox |

Scans that the tester starts keep working, because outgoing traffic is not limited.

For everyone, also without the mode, this part of the image installs AppArmor with
Debian's profiles, keeps programs from looking inside unrelated programs, hides kernel
addresses, and stops programs from loading modules into the sound server. Old terminal drivers load only for
root, and ICMP redirects, with which another computer in the network could pull traffic to itself, are ignored.
Programs also get the most random memory addresses that Linux offers. If a program that you built with
GCC's ThreadSanitizer stops with "unexpected memory mapping", start it with `setarch -R ./program`.
io_uring stays open outside the mode until Steam and a game have been tried without it.

## It can't lock the owner out

- A restart with `valcon.security=off` added to the `linux` line in the start menu (tap F4 to
  open it, then press `e`) pauses the mode for that start. It can then be turned off normally.
- Devices that are plugged in when the computer starts are trusted. If the last keyboard is
  unplugged, the next one works. Hubs always work, but what is behind them is refused.
- Bluetooth stays on if a keyboard or mouse uses it when the mode is turned on.
- The screen lock is left alone if the account has no password, as on the live image.
- `on` refuses to run over SSH, because the firewall would cut the connection.

## How it works

The earlier values go to `/var/lib/valcon-security/state.json` before anything changes.
Most changes are made in the running system only, and `valcon-security.service` makes them
again at startup. The screen lock and the Firefox part are files in `/etc/xdg` and
`/usr/local`. `check` compares each part with the running system, so it also notices when
another program undid one.

A settings application can show the page with `SecurityPage` from
`/usr/lib/valcon-security/window.py`, or read `pkexec valcon-security check --json`.

## Known limits

- User namespaces stay on: Firefox and the sandboxes of Valcon's own tools need them, and
  they are a common way to attack the kernel.
- Firefox still talks to the Wayland display and the sound server directly. An attacker who
  controls it completely can read and change the clipboard in the background, cover the
  screen, and could try to get out through those. Don't copy passwords while it is open.
- Firefox uses the same settings folder with and without the mode. An add-on or setting that
  an attacker plants there stays after the mode is turned off.
- Firefox can still reach services on this computer's own address, 127.0.0.1.
- Screen readers can't read a locked-in Firefox. Leave this part out if you need one.
- `/usr/lib/firefox-esr/firefox-esr` started by its full path is not locked in. `check`
  reports it while it runs.
- Someone who can hold the computer can plug a device in while it is off, or use the boot
  option above. Disk encryption is what protects a lost computer.
- Connections that were open when the mode is turned on stay open.
- Tested in QEMU only. Not tested: real Bluetooth, docking stations, sleep, cameras and
  security keys.

## Kernel modules with a known hole

This works all the time, with the mode on or off. Debian's newest Linux can lack a fix for some days or weeks.
`/usr/lib/modprobe.d/valcon-*.conf` then sends a module with a published hole through `/usr/lib/valcon/module-guard`, which
loads it only if the running Linux has the fix. So it opens by itself after the kernel's update.

| Module | Hole | Loads from Linux | Doesn't work until then |
| --- | --- | --- | --- |
| `tls` | CVE-2026-145930 | 6.12.122, 7.3.9 | Bonding of network cards, and cards by Chelsio and Netronome for data centers |

## Drivers that stay out

This works all the time too. Any program can make Linux load a driver by asking for its protocol or file system, and
many holes that make a program root were in drivers that hardly anyone uses. `/usr/lib/modprobe.d/valcon-rare.conf`
stops that for 65 of them, such as SCTP, RxRPC, ATM and UFS. Usual disks, VPNs, Bluetooth and games don't need them.

What you may notice: a program that uses SCTP says "Protocol not supported", and an old disk with UFS or Minix
"unknown filesystem type". Load the driver by its name and try again; it stays until the next start:

    sudo modprobe sctp

Nmap's SCTP scans work without it. IPsec stays open, because VPN programs from Debian need it.

## Test

    tests/test_rare_modules.sh        # the list names nothing that is needed
    sudo python3 ../tests/security_test.py

It puts the image on a virtual disk and attacks it with the mode on and off, across
restarts. Results and screenshots go to `../tests/results-security/`.
