# Valcon Privacy

A switch for your own VPN, a block for everything outside it, and a separate browser that
uses Tor. All of it is off until you turn it on.

    valcon-privacy import FILE      # a WireGuard .conf or OpenVPN .ovpn file; does not connect
    valcon-privacy import FILE NAME USER   # when its server wants a user name, as companies' do
    valcon-privacy on [NAME]
    valcon-privacy block on         # nothing leaves outside the VPN
    valcon-privacy status           # what is true right now (--json for programs)
    valcon-privacy off              # disconnect and remove the block
    valcon-privacy browse           # private browser over Tor

The shield in the bar opens a small panel with the same switches (`com.cazonet.valcon.privacy`,
a Plasma widget for horizontal and vertical bars). It shows what `status` finds, not what was
clicked last: a check mark when all traffic goes through the VPN, an empty shield when it is off,
and a filled shield with an exclamation mark for everything else. While nothing is on, it asks
again only when a connection or the watching service changes.

While a VPN is on, your own address in it stands beside the shield, and a click copies it. That is the
address that a target sends an answer to. It also shows for a VPN that you started in a terminal, such as
`openvpn lab.ovpn`. A bar at the side has no room for it, so there it is in the panel. In a terminal:
`valcon-privacy address`.

A hidden bar comes out for a moment whenever the shield changes, for example when the VPN drops,
and stays as long as the block has failed.

**Valcon Privacy** in the launcher does the same in a window, and **Private Browser** opens
the browser. Run the command as yourself, not as root.

## A free VPN

Valcon has no VPN servers of its own. **Get a free VPN** in the window leads to Proton VPN's free
plan: it opens Proton's pages, sees the downloaded WireGuard file in Downloads, adds it and turns
it on. The account is the user's own. Valcon doesn't make it, because Proton forbids automated
sign-ups and more than one free account for a person. The plan has no data limit, works on one
device at a time and lets Proton choose the country. The file has to be extended after a year.

## What it does not do

It does not make anyone anonymous. The VPN's owner sees where the traffic goes, and web
sites can still recognize a person or a browser. The window says so.

It does not hide who ran a test. Scans go through the VPN like everything else, so tell the
client the VPN's address first. Valcon's record of a test stays as it is. Scans never use Tor:
results become unreliable, and strangers' computers would carry the client's data.

## The VPN switch

VPNs are ordinary NetworkManager connections with four settings of our own:

- They connect only when asked. `nmcli connection import` connects at once.
- Only the account that added them can see or use them.
- Only the VPN's DNS server is asked. By default the network's own server stays as a second
  choice, and lookups go there when the VPN's is slow.
- They all use the network device `valcon-vpn`, so only one can be on, and the block can name it.

Commands inside a VPN file (`PostUp`, `up`) are never run.

The state comes from the routing table, the DNS servers in use, the kernel's firewall and the
traffic that comes back, not from what was asked for. "On" means that IPv4, IPv6 and DNS go
through the VPN or nowhere. A VPN for one network only, or one that leaves IPv6 outside, is
shown as such. A server that stops answering shows after 10 seconds of unanswered traffic.

## The block

`valcon-privacy-block` is the only part that runs as root. It loads two firewall tables of its
own and touches no others:

- `inet valcon_privacy` lets out only the tunnel, the VPN's encrypted packets, DHCP and IPv6
  neighbour discovery. It covers containers too.
- `netdev valcon_privacy` does the same on the network card, for scanners and other programs
  that write packets themselves and so pass by the first table.

It stays until it is turned off: when the VPN drops, after a restart, and for every account.
If it can't be loaded at startup, the network does not start; `valcon-privacy off` repairs that.
Printers and other devices on the local network are blocked too.

Members of the `sudo` group at the computer need no password for it. Others need an
administrator's.

The server's name is looked up before connecting, and its address is saved, because behind
the block nothing can be looked up. If the server moved, turn the switch off and on again.

## The private browser

Debian's Firefox with a throwaway profile, in a sandbox without a network. Its only way out is
one socket that leads to Tor, so a page or a wrong setting can't go around it. Tor runs as the
user, only while the browser is open. Nothing else uses it. Downloads are kept in
`Downloads/Private browsing`.

Tor Browser hides more: all its users look alike to a web site, and Firefox's don't. The start
page says so and links to it. It is not in the image because Debian does not package it, and its
updates have to come from the Tor Project.

Where a network blocks Tor, put `UseBridges 1` and `Bridge` lines in `/etc/valcon-privacy/torrc`.

## Signing in to a network

Hotels, trains and cafés answer in place of the internet until a page of theirs is filled in.
`valcon-privacy signin` opens that page in Debian's Firefox with a throwaway profile, in a sandbox
that sees no files. It asks the network's own DNS server, as these pages need. The block and the
VPN rest while it is open, and come back when the sign-in worked, when the window is closed, or
after ten minutes.

If the sign-in program is killed (`kill -9`), only the block comes back, after ten minutes at most: a service of
the system watches it. Nothing brings the VPN back then, so turn it on again. With the block on, nothing leaves the
computer until you do. Without the block, traffic goes outside the VPN, and the shield shows that.

To notice such a network, Valcon asks deb.debian.org for one page after joining it. A message with
a button appears when something else answers, and another when nothing answers at all. With the VPN or the block on, it asks nothing.
Settings, Internet, "Notice sign-in pages" turns this off.

## Private name lookups

Off by default. `valcon-privacy names quad9` or `cloudflare` sends every name that this computer
looks up encrypted to that service, so the network's owner can't read or change the lookups. The
service itself sees them. Unbound does the work, listens on 127.0.0.54 only, and runs only while
this is on. It is turned on only if a first lookup gets through, and never falls back to readable
lookups: where a network blocks them, no name is found until it is turned off.

NetworkManager learns of it through a connection on the loopback device with DNS priority -40.
That is before every network and after a VPN of Valcon's (-50), so a VPN keeps its own server.
Names that end in local, lan, internal, intranet, corp, home or private are not sent out.

## Known limits

- The VPN ends when its user signs out. The block stays.
- With private name lookups on, names that only the network's own router knows are not found, a VPN
  that was not added with Valcon keeps its server but it isn't asked, and containers of Docker ask
  Google's servers, which is Docker's own choice when it finds only a local one.
- A network's server is still asked for deb.debian.org, readable, to notice a sign-in page, and for
  everything on that page.
- A program that runs as root can remove the block.
- A VPN that needs a proxy or a `tap` device is not supported.
- While a network's sign-in page is open, the block and the VPN rest, for ten minutes at most.
  Programs that are open can reach the network, and the internet once it lets them, in this time.
  If the sign-in program is killed, the VPN stays off until it is turned on again.

- VPNs added elsewhere, such as Cisco's or Fortinet's in Settings, are not part of the switch. It says
  when one is on, and the block cuts it off.

## Test

    sudo tests/run.sh                    # leaks, a hotel's page, name lookups, Tor and a restart, in small virtual machines
    python3 ../tests/privacy_test.py     # the windows, on the desktop image
    QT_QPA_PLATFORM=offscreen python3 tests/test_free.py   # the steps to a free VPN
    sudo unshare -n python3 tests/test_address.py          # your own address in a VPN

The first makes its own small internet with a router, DNS, a web site, VPN servers and a Tor
network, and records what crosses the cable. It first checks that each way to leak is seen with
the VPN off.

Not tested: the real Quad9 and Cloudflare, a real hotel's network, a commercial VPN (only a file of the form that Proton's have), the real Tor network, Wi-Fi, mobile modems and other physical hardware, and waking from
sleep.
