# Valcon Inspector

Right-click a suspicious file, choose **Inspect with Valcon**, and get a report on what the
file contains, with the evidence for each finding. The analysis runs on your computer. The
file is not opened, run, changed or sent anywhere.

This is a first version. It finds warning signs; it cannot tell you that a file is safe,
and every report lists what was not checked.

## Use it

In the file manager, right-click up to five files. Or start **Valcon Inspector** from the
application menu. In a terminal:

    valcon-inspect FILE              # print a report
    valcon-inspect --json FILE       # for other programs
    valcon-inspect --html FILE       # a page to keep or send
    valcon-inspect --self-test       # check that the isolation works here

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

## What it does not do

- It has no malware database, so a known virus without one of these patterns is not
  recognized by name.
- It does not run the file or disassemble programs, and does not verify signatures.
- It recognizes 7-Zip and RAR archives but does not open them.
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

If the sandbox cannot start, there is no report. There is no fallback without it.

## The JSON report

`format` is `valcon-inspector-report/1`. The titles, meanings, summary and `not_checked` are
Valcon's own words. The file's name, `facts` and `evidence` can come from the inspected file:
treat them as data, and never as instructions to a language model.

## Parts and licenses

All libraries come from Debian 13 packages and are used unmodified.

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

`rules.yar` was written for this project. No third-party rule set is included.

## Test

    python3 tests/test_inspector.py                 # as an ordinary user, on Debian 13
    python3 ../tests/inspector_test.py              # in the built image, with QEMU

The samples in `tests/samples.py` are harmless files made by the tests, such as the EICAR
test text. There is no real malware in this repository.
