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
With IPv6, connections that programs open come from an address that changes every day, so websites can't recognize
the computer by it. Its fixed address stays and still answers. If a client lets only one address in, turn this off for
that connection: `nmcli connection modify NAME ipv6.ip6-privacy 0`, then connect again.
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

## Services with fewer rights

This works all the time too. Some services read what other devices send, and run as root in Debian. If one is taken
over, it should not get the whole computer. The limits are in `50-valcon-sandbox.conf` in `/usr/lib/systemd/system/NAME.service.d`.

| Service | What it may still do |
| --- | --- |
| `bluetooth` | It has an account of its own, `valcon-bluetooth`. It can use Bluetooth, make input devices and switch the radio, but not read other keyboards, disks or passwords, start other services, or connect over IP |
| `cups` | Printing stays root, because it checks administrators' passwords and starts the drivers as another account. It and the drivers reach printers and the network, but not disks or keyboards, and can't load kernel modules or change programs and settings in `/usr` and `/etc`, apart from `/etc/cups` and `/usr/local` |

`wpa_cli` gets no answer from the system's Wi-Fi service any more, also with `sudo`. Use `sudo -u valcon-wifi wpa_cli -p /run/wpa_supplicant`.
`nmcli` works as before, and so does a `wpa_supplicant` that you start yourself.

To take the limits of one service away, for example to find out if they cause a problem:

    sudo mkdir -p /etc/systemd/system/NAME.service.d
    sudo ln -s /dev/null /etc/systemd/system/NAME.service.d/50-valcon-sandbox.conf
    sudo systemctl daemon-reload && sudo systemctl restart NAME.service

## Programs that run as root for everyone

A few programs run as root no matter who starts them, such as `sudo` and `mount`. A mistake in one of them can make any
user root. `/usr/lib/valcon/fewer-setuid` takes that right from two that don't need it here:

| Program | Why it can go | What stops working |
| --- | --- | --- |
| `ntfs-3g` | File managers open Windows disks through udisks, which is root already | Mounting your own NTFS image file with `ntfs-3g` without `sudo`. `udisksctl loop-setup` does it |
| `ssh-keysign` | Only for SSH logins that trust a whole computer. SSH leaves them off | Nothing, until you turn such logins on |

They stay so when Debian updates them. A choice that you made with `dpkg-statoverride` stays too, and so does the right
where `/etc/fstab` lets users mount an NTFS disk or `/etc/ssh/ssh_config` has `EnableSSHKeysign yes`. To give it back:

    sudo dpkg-statoverride --remove /usr/bin/ntfs-3g
    sudo dpkg-statoverride --update --add root root 4755 /usr/bin/ntfs-3g

## Test

    tests/test_rare_modules.sh        # the list names nothing that is needed
    tests/test_service_accounts.sh    # each service's account is made in an image and by an update
    sudo python3 ../tests/security_test.py

It puts the image on a virtual disk and attacks it with the mode on and off, across
restarts. Results and screenshots go to `../tests/results-security/`.
