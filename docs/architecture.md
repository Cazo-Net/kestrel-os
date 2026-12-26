# How the small Buildroot system is put together

This page is about the [small Buildroot system](../README.md#the-small-buildroot-system) only. The desktop, which is
Valcon OS as people use it, is described in [`desktop/README.md`](../desktop/README.md).

**Buildroot is a pinned input.** `scripts/fetch-buildroot.sh` checks out the tag in
`upstream.env` and stops if the commit differs or the tree has local changes. We use the
2025.02.x series because Buildroot supports it for three years. To upgrade, edit
`upstream.env`, move `upstream/buildroot` away, and run `make build test`.

**The kernel comes through Buildroot.** We build the 6.12 LTS release that the pinned
Buildroot carries, and its hash is checked on download. `external/board/valcon/linux.config`
is a minimal configuration; the kernel's defaults fill in the rest.

**Branding has one source.** `post-build.sh` reads `VERSION` and writes `/etc/os-release`
and `/etc/issue`. `valcon-info` reads the live system and runs at the end of boot.

**Login.** The `valcon` user (uid 1000) is in `wheel`, which may use `sudo` with a
password. Root password login is disabled. The password in `users.table` is stored as a
fixed hash, because Buildroot would otherwise salt it randomly and no two builds would match.

**Reproducibility.** `BR2_REPRODUCIBLE` fixes timestamps, and the root filesystem has a
fixed UUID and hash seed. Builds are comparable only at the same path, so
`scripts/check-reproducible.sh` builds twice in the same place.
