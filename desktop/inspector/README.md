# Valcon Inspector

Right-click a suspicious file, choose **Inspect with Valcon**, and get a report on what the
file contains, with the evidence for each finding. The analysis runs on your computer. The
file is not opened, run, changed or sent anywhere. With a malware database, which you choose
to download, it also names known malware.

This is a first version. It finds warning signs; it cannot tell you that a file is safe,
and every report lists what was not checked.

## Use it

In the file manager, right-click up to five files. Or start **Valcon Inspector** from the
application menu. In a terminal:

    valcon-inspect FILE              # print a report
    valcon-inspect --json FILE       # for other programs
    valcon-inspect --html FILE       # a page to keep or send
    valcon-inspect --self-test       # check that the isolation works here
    valcon-inspect --database        # show the date of the malware database
    valcon-inspect --update-database # download or update it

The exit status is 0 when a report was made, whatever it says, and 1 when none could be made.

## What it checks

| File | Checks |
| --- | --- |
| Any | Misleading names, contents that don't match the name, web addresses, and patterns such as encoded PowerShell, download-and-run commands and remote shells |
| Windows programs | Writable or packed code, extra data, functions for code injection and keyboard capture |
| Linux programs | Writable or packed code, executable stack, unusual loader |
| Office and RTF | Macros, automatic macros, what they call, remote templates, embedded objects, DDE, Excel 4 macro sheets |
| PDF | JavaScript, launch actions, attached files, disguised names, including inside compressed streams |
| ZIP, tar, gz, bz2, xz | Programs inside, misleading names, paths that escape the folder, extreme sizes. Files inside are checked for patterns, one level deep |
| Shortcuts and launchers | The command they run |
| Any, with the malware database | Known malware by name, with [ClamAV](https://www.clamav.net/), also inside archives |

## The malware database

The image has the scanner but no database. Without one the report says that known malware
was not checked. The report window has a button to download or update the database.

- **Only when you ask.** Nothing is downloaded in the background. Debian's update service
  for ClamAV is switched off (`hooks/0550-inspector.hook.chroot` says how to have it back).
- **What the download reveals.** It comes straight from ClamAV (`database.clamav.net`), which
  sees your internet address, the ClamAV version and a random number that identifies the
  updater. Nothing about your files is sent. Inspecting a file never uses the network.
- **Its age is always shown.** After 7 days the report warns that newer malware may be missed.
- **Size.** 113 MB on 22 December 2026, with 3.6 million signatures. Incremental updates can
  make it larger on disk.
- **Memory and time.** ClamAV loads the whole database for each file. Measured on a server
  with that database: 1.1 GB of memory while it runs, and 8 to 16 seconds per file. If too
  little memory is free, this check is skipped and the report says so. Files are scanned one
  at a time.
- **Where it is.** In `~/.local/share/valcon-inspector/malware-database`, for each user. Delete
  the folder to remove it. In the live system it is in memory and is gone after a restart.

A match can be wrong, and no match does not mean that a file is safe: new and targeted malware
is usually not in any database.

## What it does not do

- It does not remove malware or watch the system. It looks at the files you choose.
- It does not run the file or disassemble programs, and does not verify signatures.
- Its own checks recognize 7-Zip and RAR archives but do not open them. ClamAV opens 7-Zip;
  Debian's build of it does not open RAR.
- It analyzes the first 128 MiB of a larger file, and says so in the report.
- The file manager makes previews on its own. A preview of a hostile file is made outside
  this sandbox, before you right-click. Turn previews off in folders with suspicious files.

## How it is isolated

Parsers of hostile files can have bugs that the file exploits, so the design assumes that
the analysis process may be taken over.

1. The trusted side (`sandbox.py`) copies the bytes into sealed memory. It never interprets
   them. The original is opened once, for reading only.
2. Each check runs `worker.py` in its own [bubblewrap](https://github.com/containers/bubblewrap)
   sandbox. It has no network, no user files, no `/proc` or `/dev`, no shell, and nothing it
   can write to. A system call filter also blocks starting processes and opening sockets.
3. Each check has limits: 768 MiB of address space, 25 seconds of processor time, 40 seconds
   in all, and 4 MiB of output.
4. The result is not trusted either. A check can only name findings that are in
   `catalogue.py`, which holds all the wording. For evidence at a position in the file, the
   trusted side reads those bytes again from its own copy.

Evidence marked "Unpacked from" comes from decompressed content. It has no single position
in the file, so it is shown as the check reported it.

ClamAV runs in the same kind of sandbox, with these differences: it can read the database, it
can write to a private temporary folder in memory (512 MiB at most), and its limits are 4 GiB
of address space and 240 seconds. Its system call filter is a list of what it may do, without
new processes or sockets. Only the names of signatures are taken from its output.

The updater has network access, so it runs in a sandbox that holds only the database folder.
It checks ClamAV's signature on what it downloads.

If the sandbox cannot start, there is no report. There is no fallback without it.

ClamAV itself has had flaws that a crafted file could use. Debian 13 has version 1.4.6, and
1.4.7 [fixes several](https://blog.clamav.net/2026/), so the image has 1.4.7 built from
Debian's sources by `clamav/build.sh`. Debian's own update replaces it when it comes. If a
file does take over ClamAV, the sandbox keeps it away from the user's files and the network,
but the file could hide that it is known malware. The other checks run separately.

## The JSON report

`format` is `valcon-inspector-report/1`. The titles, meanings, summary and `not_checked` are
Valcon's own words. The file's name, `facts` and `evidence` can come from the inspected file:
treat them as data, and never as instructions to a language model.

## Parts and licenses

Everything comes from Debian 13 packages and is used unmodified, except that ClamAV is
Debian's newer 1.4.7.

| Component | Use | License |
| --- | --- | --- |
| bubblewrap | Sandbox | LGPL-2.0-or-later |
| libseccomp, python3-seccomp | System call filter | LGPL-2.1 |
| libmagic (`file`), python3-magic | File type | BSD-2-Clause, MIT |
| YARA, python3-yara | Patterns | BSD-3-Clause, Apache-2.0 |
| pefile | Windows programs | BSD-3-Clause |
| pyelftools | Linux programs | Public domain |
| olefile | Office files | BSD-3-Clause |
| PySide6 | Window | LGPL-3.0 |
| ClamAV 1.4.7 (`clamscan`, `freshclam`) | Known malware | GPL-2.0-only |

ClamAV is run as a separate program and is not linked, because its licence does not combine
with GPL-3.0. Its database is not part of Valcon: each user gets it from ClamAV. Don't add it
to an image or a mirror without ClamAV's permission.

`rules.yar` was written for this project. No third-party rule set is included.

## Test

    python3 tests/test_inspector.py                 # as an ordinary user, on Debian 13
    python3 ../tests/inspector_test.py              # in the built image, with QEMU

The samples in `tests/samples.py` are harmless files made by the tests, such as the EICAR
test text and a tiny malware database with made-up signatures. There is no real malware in this repository.
