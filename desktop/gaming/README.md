# Gaming add-on

Adds Steam to Valcon, only when the user asks for it. The image contains no Steam, no
32-bit packages and no extra package source: just this small tool, the **Valcon Gaming**
window and its menu entry.

    valcon-gaming info                          # what it would change
    sudo valcon-gaming install
    sudo valcon-gaming remove                   # keep the games
    sudo valcon-gaming remove --delete-games    # delete the account and its games too

## What installing changes

| Change | Why | On removal |
| --- | --- | --- |
| The `i386` architecture and Debian's 32-bit libraries | Steam is a 32-bit program | Removed, unless other software uses them |
| Debian's `contrib` section, pinned so that only `steam-installer` can come from it | Debian keeps the package there | Removed |
| An account named `gaming`, without extra groups or administrator rights | Games are not sandboxed: a game can do anything its account can | Closed, or deleted with `--delete-games` |
| A polkit rule for that account. It may set the brightness and put the computer to sleep, and shut it down if nobody else is logged in. The rest is refused without asking for a password | Debian lets anyone at the screen change the network and open drives, and a game could read the administrator's password from a real prompt | Removed |
| A logind setting, and a line in `/etc/cron.deny` | Nothing in that account runs on after it logs out | Removed |
| A Steam menu entry that locks the work desktop and then opens the login screen | So that Steam does not start in the work account. If the desktop does not lock, the login screen does not open | Removed |
| Home folders that other accounts could open are made private | To keep client files away from games | Stays |

The packages take about 600 MB (150 MB to download) on the preview image's package set.
Steam and the games come on top.

## What the gaming account does not keep apart

The window says most of this before anything is installed.

- **The network.** A game can reach whatever this computer can, including a client's network
  over a VPN that is connected.
- **Names of running programs and their options.** Linux shows them to every account.
- **Files outside home folders**, such as in `/tmp` or `/opt`, if their permissions let every
  account read them.
- **Devices that Debian gives to whoever is at the screen:** the microphone, cameras, phones,
  CDs, security keys and the switch that turns Wi-Fi off. A game that opened one of them
  keeps it until the gaming account logs out.

While Steam runs, it also listens for other computers on the local network. Valve lists UDP
27031 to 27036 and TCP 27036 for [Remote Play](https://help.steampowered.com/en/faqs/view/2EA8-4D75-DA21-31EB),
and Valcon has no firewall. This was not tested.

## When something goes wrong

An install that fails is undone. One that is cut short, such as by a power failure, is
cleaned up by `valcon-gaming remove`. The live image refuses the add-on, because it would
lose it at shutdown.

If an administrator has set `KillUserProcesses=yes` for logind, which is off in Debian, the
add-on's `KillOnlyUsers=gaming` turns that off for the other accounts. Name them there too.

## Steam's license

Valve's [Steam Subscriber Agreement](https://store.steampowered.com/subscriber_agreement/)
grants users a personal, non-commercial license and does not let others distribute the
client without Valve's written consent. So Valcon does not ship it. Debian's
`steam-installer` package is free software with none of Valve's files in it. When the user
first starts Steam, it asks, downloads the client from `repo.steampowered.com` and checks
its SHA-256. The user accepts Valve's terms with Valve.

## Not included

- NVIDIA's closed driver. The window tells owners of an NVIDIA card that many games need it.
- `steam-devices`, which some controllers need. It lets any program of the active user
  create virtual keyboards and mice.

## Test

    tests/run.sh                       # installs and removes it in throwaway containers
    python3 ../tests/gaming_test.py    # does it on the desktop, in QEMU, and tries what games may not do

Neither test signs in to Steam or runs a game.
