# Valcon OS development status

Version 0.1.0-alpha, x86_64. Last updated 22 December 2026.

**The image compiles from clean, boots in QEMU, and passes all 14 boot checks.** It has
not been run on physical hardware.

The project was called Kestrel OS until 22 December 2026. The results below are from the
renamed image, except the reproducibility check, which ran just before the rename.

This file covers the Buildroot image. The Debian-based desktop preview is separate, in
[`desktop/`](desktop/README.md), and none of the results below apply to it.

## Versions

| Component | Version |
| --- | --- |
| Buildroot | 2025.02.21, commit `6b6878cd7492cbe4aa0850b649a07599569022c0` |
| Linux | 6.12.119 |
| C library | glibc 2.41 |
| Compiler | GCC 13.4.0 |
| BusyBox | 1.37.0 |
| Python | 3.12.16 |
| sudo | 1.9.17p2 |

## Verified

The evidence is in `tests/results/`.

| Requirement | Result |
| --- | --- |
| Compilation | Succeeds in about 41 minutes on 4 CPUs |
| Kernel boot | Login prompt 10 seconds after start, without hardware acceleration |
| Identity at boot | Name, version, vendor and architecture shown on the console |
| Root filesystem | ext4, mounted read-write, 27 MB used |
| Terminal | Serial login as the non-root user `valcon` |
| Python | Runs, and imports standard modules |
| Network | `eth0` gets an address by DHCP, and the gateway answers |
| Memory | 33 MiB in use of 486 MiB |
| Reboot and shutdown | Both complete cleanly, with the root filesystem remounted read-only |
| Reproducible build | `bzImage` and `rootfs.ext2` had the same SHA-256 in two clean builds, before the rename |
| License collection | `make legal-info` completes |

## Limits and open work

- The login password is public and the same in every image. Change it before any use
  outside a test VM.
- The login prompt on the QEMU graphical window is configured but not tested. Only the
  serial console is.
- Network tests reach QEMU's virtual gateway only, not the internet. Python has no SSL
  module, so it cannot open HTTPS connections.
- Reproducibility has not been rechecked since the rename. The check used one machine and
  one path. The first of the two builds was run separately, then compared with
  `scripts/check-reproducible.sh --reuse`.
- There is no bootloader or installer. QEMU loads the kernel directly.
- There is no continuous integration.
- `core/`, `ui/` and `runtime/` are empty placeholders.
- `cli/` holds the `valcon scan` client. Its tests pass against a fake local server. It is in
  no image yet and has not been used with a live CAZO server.
- Valcon OS's own code has no license yet.
- `make legal-info` does not save the Buildroot source itself. Include it, at the pinned
  commit, when you distribute images.
