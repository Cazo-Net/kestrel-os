# Valcon Storage

By default the live system forgets everything at shutdown. Valcon Storage lets the USB stick
that Valcon started from keep files, settings, networks and installed applications,
encrypted with a passphrase. It is optional, and a session that keeps nothing stays one key away.

**A forgotten passphrase means lost data.** Nobody can recover it, CAZO NET included.

## Use it

You need a stick of 16 GB or more, written with a tool that copies the image as it is, such
as balenaEtcher.

1. Start Valcon, open **Valcon Storage** from the launcher and choose a passphrase of at least
   12 characters that is hard to guess. Files from the session so far are copied into the storage.
2. Restart. Valcon asks for the passphrase each time it starts, and the same passphrase
   unlocks the screen.
3. To start without the storage, press Enter without typing a passphrase, or choose "Keep
   nothing" in the start menu, which opens with F4.

In a terminal: `valcon-storage status`, `create`, `change-passphrase`, `repair` and `delete`.

Copy important files somewhere else too: sticks wear out and get lost.

## Updates

With the storage open, Debian's security updates install by themselves and stay installed.
The kernel is the exception. The stick always starts the kernel in the image, so kernel fixes
arrive only with a newer image.

Writing a newer image to the same stick keeps the storage, because it begins 8 GiB into the
stick and the image is shorter. The home folder and the saved networks carry over. Everything
else belongs to the old image and is removed: installed applications, and changes in `/etc` and
`/var`. Copy your files elsewhere before you write to the stick. A tool that formats the stick or
unpacks the image onto it can destroy the storage.

## How it works

| File | Purpose |
| --- | --- |
| `usr/bin/valcon-storage` | Creates, changes, repairs and deletes the storage. Runs as root |
| `usr/bin/valcon-storage-window` | The window, which calls `valcon-storage` |
| `usr/lib/live/boot/9995-valcon-storage` | Asks for the passphrase and opens the storage while the system starts |
| `usr/lib/live/config/0032-valcon-storage` | Turns on the user's password, the screen lock and the updates |

- The storage is a LUKS2 volume with an ext4 file system. It has no entry in the partition
  table. Creating it changes nothing in the part of the stick that starts, and Windows does
  not offer to format it.
- Only the disk that holds the running system is used, and only if it is connected by USB. The
  start code replaces live-boot's own search, which would open a matching partition on any
  disk of the computer.
- The start screen has a US keyboard. With another layout, the storage also accepts what the
  same keys give on a US keyboard. A character that can't be typed there is refused.
- `persistence.conf` is written at each start. Changes to the system go in a folder named
  after the image, `system-<id>`, so they are never laid over a different image.
- Anything else that has to survive a newer image goes, as root, in its own folder in
  `/run/live/persistence/valcon-storage/`. The first-start setup keeps its answers in `setup/` there.
- The image must stay under 8 GiB. `build.sh` checks that.

To read the storage on another Linux computer, with the stick as `/dev/sdX`:

    loop=$(sudo losetup -f --show -o 8G /dev/sdX)
    sudo cryptsetup open "$loop" valcon-storage
    sudo mount /dev/mapper/valcon-storage /mnt      # the files are in /mnt/home

## What it does not protect against

- Someone who uses the computer while the storage is open and the screen is unlocked.
  `sudo` asks for no password, as in any live session.
- Someone who changes the start files on the stick and gives it back to you. Only the storage
  is encrypted, not the system. If a stick was out of your hands, write the image again.
- Reading what was on the stick before. Creating the storage does not overwrite old data in the free
  space. Deleting it destroys the keys, but flash memory can keep old copies of them.

## Test

    python3 tests/storage_test.py --work /tmp/vm --newer another-build.iso

It uses virtual disks only. See the top of the file for what it does.
