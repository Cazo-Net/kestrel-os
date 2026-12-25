# Updates between images

An image brings most of Valcon's own files without a Debian package. So an update for systems that are already
installed comes as packages, built from the same repository.

| Package | Brings |
| --- | --- |
| `valcon-system` | Every file of Valcon in `/usr` that changed since the image of 24 December 2026 |
| `valcon-archive-keyring` | The update server's address and public key. An update of it needs `valcon-system`, which is how systems that never had that package get it |
| `valcon-cli` | The `valcon` command |
| `valcon-tools` | The menu and helpers of the testing tools; the tools have packages of their own, under their own names |

The list of updates in Valcon Settings and `valcon update` show what a package is, not its name: "Katana" for
`katana`, "Valcon's apps and settings" for `valcon-system`. A new package of Valcon's own needs a line in
`package_titles.py` of Valcon Settings; the tools are in [`../desktop/tools/names.list`](../desktop/tools/names.list).

## Build an update

On Debian 13, with the repository's whole history:

    sh ../desktop/desktops/kde/app-start/build.sh "$PWD/OUT"          # as root in a container
    VERSION_SUFFIX=+1 ./build-packages.sh valcon-archive-keyring.pgp OUT
    VERSION_SUFFIX=+1 ../desktop/tools/build-packages.sh OUT tools    # as root in a container

Count the suffix up with each update. `update-files.sh --list` names what will be in it. When the counter of Valcon
Monitor changed, the second command compiles it and needs `clang gcc make libbpf-dev`.
When the wallpapers changed, it draws them, which takes about two minutes and needs `python3-numpy python3-pil
librsvg2-bin`.

The first command builds the packages of KDE that open programs sooner; `update-files.sh --built` names them.
`valcon-system` recommends at least these versions, so an update from Debian can still replace them. When a patch
changes, count up `~valcon1` in that `build.sh`, or no installed system gets the change.

After going back, `valcon-undo` refuses exactly the versions that were undone, these packages among them. Such a
system gets the next `valcon-system` all the same, and these packages when `~valcon1` was counted up, or after
`valcon-undo allow`.

The apps and the parts of the desktop in C++ (`desktop/apps/native`, and `decoration`, `files`, `games`, `minimize`, `rescue`,
`screencast`, `screenshot`, `style` and `system` in `desktop/desktops/kde`) are compiled again when one of their files changed, and so is
the program between the boot screen and the desktop (`startup/boot-end.c`). That
needs the packages in `desktop/apps/build-packages.list` and `desktop/desktops/kde/build-packages.list`, from the same Debian 13
as the image. A new part needs a line in `update-files.sh`.

KDE's programs in `desktop/desktops/kde/apps` are packages of their own, and share `look.h`, `look.cpp` and `shape.h` with
Valcon's apps. When one of these changes, raise the number after `~valcon` in `desktop/desktops/kde/apps/build.sh`, build
the four packages with it, and put them into `OUT`. `update-files.sh` stops until the number is raised.

`update-files.sh` stops at a change that an update can't carry yet: a build hook, a file in `/etc`, a file that belongs
to a Debian package, a generated part of the desktop, or a file that was taken away. Such a change needs a
way of its own in `valcon-system.postinst`, or a package of its own. A commit whose message ends with the line
`Image-Build-Only: yes` is left out: it changes how an image is built, but nothing that an installed system needs.

A file that the image has in no package, such as `/etc/xdg/mimeapps.list`, needs one line in `update-files.sh` that gives
it a `path` in `$files_in`. The update then puts it in place, but only where its content is one that Valcon gave it
before. A file that the owner changed or deleted stays that way.

## Test it

    tests/test_updates_auto.sh                          # the source turns itself on only for a server with our key
    tests/test_update_files.sh                          # update-files.sh stops at a change that an update can't carry
    ../desktop/tools/tests/test_packages.sh             # as root: older systems get the tools under their own names
    ../desktop/tests/update_test.py Valcon.vmdk OUT     # a ready-made machine from before the update, in QEMU
    ../desktop/tests/update_test.py Valcon.vmdk OUT --before EARLIER    # the same, from the update before

The third one installs the update from a server on this computer, restarts, and goes back to before it.
Without KVM it takes about an hour. Debian's servers stay out of it, so put
the Debian packages that `update-files.sh --needs` names into `OUT` first.

## Look for known holes

Before each release, compare the image with the lists of known holes from osv.dev:

    mount -o ro,loop filesystem.squashfs /mnt    # from the image's "live" folder
    ./known-holes.py /mnt HOLES                  # keeps the lists in HOLES; a new folder gets new ones

It names each Debian package and each library inside our own tools that has a hole with a repair. A new build brings
Debian's repairs by itself. For a tool, raise its version in `tools.list`, or the library in `go-updates.list` or
`zap-addons.list`, see [`../desktop/tools/README.md`](../desktop/tools/README.md). It compares versions only, so a hole
can be in a part that Valcon doesn't use. `CHECK_FLAWS=1`, described there, says more about Go programs.

## Publish it

Only when CAZO opens the update server, whose signing steps are in its own repository. Two rules:

- Publish an update and a new image from the same commit. An image built from a newer commit has to come with a higher
  `VERSION`, or the update would put older files in the place of newer ones.
- Installed systems offer Valcon's updates in Valcon Settings, Security, Updates. By themselves they install
  only Debian's security updates.
