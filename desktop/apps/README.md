# Valcon's own apps

Small desktop apps that belong together. They take their look from the desktop theme and run
with your own rights, never as root. They are in every desktop image.

| App | Command | What it does |
| --- | --- | --- |
| Valcon Vault | `valcon-vault` | Encrypted notes, screenshots and files, one vault for each client |
| Valcon Network Scanner | `valcon-netscan` | The devices on a network that you may scan, and what is new on it |
| Valcon Monitor | `valcon-monitor` | The computer's load, the running programs and who they talk to |

## Valcon Vault

Open **Valcon Vault** from the launcher and make a vault with a password of at least 12
characters. It refuses a password that is easy to guess, such as a common one with a year, or
the name of the vault. An entry has a title, text and any number of files. Paste a screenshot,
or drop files on the window, to add them. Text is saved as you type.

- **If you forget the password, the contents are lost.** There is no other way in.
- Adding a file copies it. The original stays where it is, unencrypted. On SSDs and USB
  sticks, deleting it does not reliably destroy it.
- The vault locks after 10 minutes without use, with the screen, and before sleep. If text
  cannot be saved, for example because the disk is full, it stays open and tells you, so that
  you don't lose the text.
- Each file's SHA-256 is recorded when it is added and compared when you save a copy. The
  activity record under **More** lists what was added, copied out and deleted.
- Vaults are folders in `~/Vaults`. To back one up, copy its folder while it is locked.
- **More > Change password** also gives the vault a new key and encrypts everything again.
  The old password then opens only copies of the vault that were made before.
- Whoever made a vault knows its key. If someone else gave you one, change its password before
  you add anything.
- `valcon-vault --folder PATH --title NAME` has the vaults in that folder and no others, for
  the workspace of one client. It refuses a folder that is a link or belongs to another user,
  and does the same if the folder above it is one.

| Key | Action |
| --- | --- |
| `Ctrl+N` | New entry |
| `Ctrl+O` | Add files |
| `Ctrl+F` | Search |
| `Ctrl+L` | Lock |

### How it is encrypted

All cryptography is [libsodium](https://doc.libsodium.org/), through Debian's `python3-nacl`.
The layout is described in `valcon_vault/store.py`.

1. A random 256-bit key encrypts the vault. It is stored locked with a key made from your
   password by Argon2id (256 MiB of memory, 3 passes), using XSalsa20-Poly1305.
2. Texts, files and the list of entries are libsodium secretstreams (XChaCha20-Poly1305).
   Each is bound to its vault and its place in it, so a changed, shortened or swapped file is
   refused, and `Check for damage` finds it.
3. Every change is written to a new file and then renamed, so a crash leaves the old version
   or the new one. The list has a spare copy from before the last change.
4. A vault from someone else is not trusted, even though its password is right. The list of
   entries must have the expected shape before anything in it is used, and links and pipes in
   the vault's folder are refused.
5. Data that the list never named is not deleted, because the folder may be only half copied.
   A damaged list, or a spare copy that is newer than the list, is kept as `index.kept-1`.

Pictures can be hostile. A pasted one is stored as it came, and pictures are decoded in a
sandbox without network or files, only when you choose **Show**.

### What it does not protect against

- Someone who controls your computer while the vault is open. The app forbids crash dumps and
  other programs of yours from reading its memory, but Python cannot promise to wipe the key
  after locking, and memory can reach an unencrypted swap area.
- Someone who puts back an older copy of the whole vault. The vault cannot tell.
- What the folder shows from outside: its name, the number of files, their sizes and dates.
- Someone who tries passwords for a long time. Valcon Vault estimates with
  [zxcvbn](https://github.com/tsyrogit/zxcvbn-c) how many guesses a password would take, and
  asks for at least nine billion. Each guess needs 256 MiB of memory and about half a second.
- Text that you copy goes to the clipboard, where other apps can read it. It is marked as
  secret, so Plasma's clipboard history leaves it out.
- The design has not been reviewed by an outside cryptographer.

## Valcon Network Scanner

Open **Valcon Network Scanner** and approve the network first: its addresses, and who allowed
the scan. **Scan** then lists the devices with their names, makers and open ports. The next
scan marks what is new, so that you notice a device you don't know.

- It contacts only the addresses that you approved. The scope is the same `scope.toml` in
  `~/engagements` that Valcon AI and Valcon Recon use, so exclusions and end dates that were
  set there count here too. A scope can have up to 4,096 addresses.
- Many networks use the same addresses. If you are on another network than before, for
  example in a hotel, it asks whether that one is approved too.
- It opens ordinary connections, reads what services say about themselves and logs in nowhere.
  It does not test for weaknesses. To scan a client's systems on the internet, use Valcon Recon.
- A phone or computer that is asleep can be missing. Scan again later.
- The kind of device is a guess from its open ports.

| Depth | Ports on each device | Extra time for each device that ignores the scan |
| --- | --- | --- |
| Quick | The 73 that devices use most | Less than a second |
| Thorough | 1 to 10000 and the usual high ones | About 1 minute |
| All ports | All 65,535 | About 5 minutes |

A quick scan of the test network, 254 addresses with 5 devices, takes 7 seconds.

### How it is built

The part that talks to devices, `valcon_netscan/engine.py`, runs in bubblewrap with the network
and nothing else: no files of yours, no desktop and no D-Bus. It needs no root, because it uses
normal TCP connections and reads the hardware addresses that the kernel learned. The window
checks each of its results against the scope and shows them as plain text. The makers come from
the IEEE's list in Debian's `ieee-data`.

It does not use Nmap, whose licence does not fit everything that Valcon may be used with.

## Valcon Monitor

Press `Meta+Esc` or open **Valcon Monitor** from the launcher. It replaces KDE's System Monitor.

- **Overview** shows the last two minutes of the processor, memory, network and disk, the
  busiest programs, and how full the disks are. Point at a chart to read a moment.
- **Programs** groups processes by the app that they belong to. Choose one to see where its
  file came from, how it was started and its connections, or to end it.
- **Network** lists connections, and says which programs accept them from other computers.

**Worth knowing** points out facts that deserve a look: a program that runs from a temporary
folder, whose file was replaced, that takes the name of a kernel process, or that other
computers can reach. None of them proves that something is wrong, and a program without them
is not proven safe. Malware with root rights can hide from any monitor that runs on the same
system.

It has no root rights, so it shows the connections of system services without the name of
their program, and it can end only your own programs. It reads `/proc` and changes nothing,
keeps no history on the disk, and does no work while its window is hidden or minimized.

| Key | Action |
| --- | --- |
| `Ctrl+1`, `Ctrl+2`, `Ctrl+3` | Overview, programs, network |
| `Ctrl+F` | Search |

## Build on the shared base

`valcon_apps/ui.py` has the colors, text sizes, cards and lists, and `valcon_apps/sandbox.py`
isolates whatever handles data from outside. A new app is a package beside them in
`includes/usr/lib/valcon-apps/`, a command, a desktop file and an icon named `valcon-NAME`.
Don't use style sheets: they switch off the theme's own controls.

## Test

    python3 tests/test_vault.py                    # storage and encryption
    xvfb-run python3 tests/test_vault_window.py    # the window; add a folder for screenshots
    xvfb-run python3 tests/test_netscan.py         # the scanner, on a made-up network
    xvfb-run python3 tests/test_monitor.py         # the monitor

They need the packages in `packages.list` and, apart from the first, a system where bubblewrap
works. `tests/network_lab.py` makes the network inside its own namespaces, so nothing real is
scanned. `../tests/apps_test.py` boots the image in QEMU and runs them there.
