# Valcon's own apps

Small desktop apps that belong together. They take their look from the desktop theme and run
with your own rights, never as root. They are in every desktop image.

| App | Command | What it does |
| --- | --- | --- |
| Valcon Vault | `valcon-vault` | Encrypted notes, screenshots and files, one vault for each client |
| Valcon Backup | `valcon-backup` | Encrypted copies of your files on a USB disk or your own server |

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
- Vaults are folders in `~/Vaults`. Valcon Backup copies them safely, also while they are open. To
  copy one by hand, lock it first.
- **More > Change password** also gives the vault a new key and encrypts everything again.
  The old password then opens only copies of the vault that were made before.
- Whoever made a vault knows its key. If someone else gave you one, change its password before
  you add anything.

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

## Valcon Backup

Connect a USB disk, open **Valcon Backup**, choose the disk and a passphrase, and the first
backup starts. After that it backs up every day by itself. If the disk is not connected, the
backup starts when you connect it. Existing files on the disk stay as they are: everything goes
into one folder, `Valcon Backup`. Disks that Valcon itself runs from are not offered.

- **If you lose the passphrase, every backup is lost.** Nobody can recover it. Keep it
  somewhere other than on this computer. Choose a long one: whoever has the disk can try as many
  as they like.
- It copies your home folder. You can add folders and leave some out. Caches, the trash and apps
  from the store are never copied, but the settings and files of those apps are.
- It keeps every backup of the last 2 days, then one for each of 14 days, 8 weeks and 24 months.
- A new backup stores only what changed. Files that are written to while they are copied are
  counted, and the next backup copies them again.
- If the disk is full or unplugged too early, the backup ends at once and says so. The backups that
  are already on it stay good.
- **Restore files** shows each backup with its folders and a search. Files go to a new folder, or
  back in place. Back in place, a file that changed since is kept next to the restored one.
- **More > Test the newest backup** reads all of it and checks every piece. If it finds damage, keep
  that disk for what can still be restored, and start a new backup on another one. New backups on
  the same disk would use the damaged pieces again.

If the disk has a Linux file system and belongs to someone else, you may not write to it. Make the
folder for the backup once:

    sudo install -d -o "$USER" "/media/$USER/DISK/Valcon Backup"

### On a new computer

Connect the disk and choose it. Valcon Backup finds the backup and asks for its passphrase. Then
restore the home folder in place, log out and in, and install your apps from the store again.
Another user name is no problem.

### Your own server

The server needs SSH and BorgBackup 1.2 or newer. **Allow this computer** makes a key and opens a
terminal, which shows the server's key and asks for your password there once. Compare the key. To
let this key do nothing but backups, put this in front of its line in the server's
`~/.ssh/authorized_keys`:

    command="borg serve --restrict-to-path ~/valcon-backup",restrict

### How it works

[BorgBackup](https://www.borgbackup.org/) does the encryption (AES-256 with BLAKE2b, mode
`repokey-blake2`), the storage and the checks. The key is stored with the backup, locked with your
passphrase by PBKDF2 (100,000 rounds). Valcon Backup adds the window, the disks and the schedule,
and refuses backups that are not encrypted. Any computer with Borg can open the backups with the
passphrase: `borg list "/media/you/DISK/Valcon Backup"`.

Between backups nothing of it is in memory. A systemd timer looks whether one is due 10 minutes
after login, at 12:30 and at 17:30, and systemd starts it when the backup disk is connected. The
backup runs with the lowest priority. A disk that it mounted itself is unmounted at the end.

A vault that changes while it is copied is copied again, so its parts always fit together. This
covers the vaults in `~/Vaults`. A restored vault never overwrites or mixes with a newer one.

Debian 13's BorgBackup has a known flaw: a backup that someone made to do harm can change files
elsewhere while it is restored (CVE-2026-62268, fixed in 1.4.5). So Valcon Backup starts Borg in a
sandbox (bubblewrap) where it can write only to a new private folder, and then moves the files to
their place itself. In a new folder it follows no links.

### What it does not protect against

- Backups that start by themselves need the passphrase, so it is kept in
  `~/.config/valcon-backup/passphrase`. Programs that run as you can read it, and so can someone
  who takes the disk of a computer that is not encrypted. With **Only when I start it**, it is not kept.
- A disk that is always connected, or a server that this computer may write to, can be wiped by
  malware on this computer. Unplug the disk after the backup.
- Files that only an administrator can read are not copied. The window lists what was skipped.
- It backs up your files, not the system.
- Restore only backups of your own. Files put back in place include settings and start-up files.

## Build on the shared base

`valcon_apps/ui.py` has the colors, text sizes, cards and lists, and `valcon_apps/sandbox.py`
isolates whatever handles data from outside. A new app is a package beside them in
`includes/usr/lib/valcon-apps/`, a command, a desktop file and an icon named `valcon-NAME`.
Don't use style sheets: they switch off the theme's own controls.

## Test

    python3 tests/test_vault.py                    # storage and encryption
    xvfb-run python3 tests/test_vault_window.py    # the window; add a folder for screenshots
    xvfb-run python3 tests/test_backup.py          # backup and restore; add a folder for screenshots

They need the packages in `packages.list`. The second needs a system where bubblewrap works.
`../tests/apps_test.py` boots the image in QEMU, runs them there and connects a virtual USB disk.
