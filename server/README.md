# Website, downloads and updates

Everything behind `valcon.cazonet.org`: the website, the system image and the signed
update repository. It runs as one small service on Railway with one private storage bucket.

| Address | What answers |
| --- | --- |
| `/`, `/download/`, `/docs/` | The website, from `site/` |
| `/download/FILE` | A redirect to the image in the bucket |
| `/apt/...` | A redirect to the update repository in the bucket |

`app.py` redirects with links that are valid for one hour, so large files never pass
through the service. **Downloads and updates are closed** until the variable
`RELEASED=yes` and the bucket's settings are set. The head of `app.py` lists every setting.

## Website

    python3 app.py                                  # http://127.0.0.1:8080
    node tests/test_site.js http://127.0.0.1:8080   # needs Playwright

The hills, falcon and themes come from the desktop itself: run
`make-art.py ../desktop` after a change to `desktop/desktops/kde/themes/`. To change the
captures, replace the files in `site/assets/shots/`. When a feature starts or stops
working, change the lists under "Where Valcon is today" in `site/index.html`.

## Updates

Valcon trusts updates through the package `valcon-archive-keyring`, which holds the public
key. `apt` refuses anything that the matching private key did not sign, even if someone
takes over the server.

The private key must never be in this repository, on the server, or in a chat.
`repo/make-key.sh` makes and checks it on CAZO's own computer, in two parts:

- The **master key** stays offline on an encrypted USB stick, with a second copy elsewhere.
- The **signing key** lasts two years and signs releases. If it leaks, the master key
  replaces it and installed systems keep working.

To publish, with the signing key in GnuPG and the bucket's settings in the environment:

    ../packaging/build-packages.sh valcon-archive-keyring.pgp debs/
    repo/build-repo.sh debs/ output-repo/apt
    repo/upload.py output-repo/apt apt

A published package never changes. For a fix, set `VERSION_SUFFIX=+1` or raise `VERSION`.

`sudo tests/test_updates.sh DEBIAN_ROOT` tests the whole path with a throwaway key: install,
upgrade, downgrade, a changed package, and a repository signed by someone else.

## Source code of the image

Whoever gives out the image must also give out the source code of the GPL programs in it, in
the same place. Pointing to Debian is not enough. For each published image:

    ../packaging/collect-sources.py valcon-desktop-VERSION-amd64.iso output-sources
    ../packaging/tests/test_sources.py output-sources
    repo/upload.py output-sources download

Link `SOURCES.txt` and the archives next to the image on the download page, and keep them
there for at least three years after the image is last offered. The 0.1.0-alpha image
needs 5.2 GB. An image with packages that are not from Debian also needs
`packaging/extra-sources.txt` or `--add`; the program stops and names what is missing.

## Before the first public release

- The signing key does not exist yet, so no image trusts this server.
- The image is a live system without an installer, so updates are lost at shutdown.
- The password `valcon` is the same for everyone.
- Valcon's own code has no licence.
- The source code of the image has to be collected again for the final image and uploaded
  with it.
- The repository's `Release` file has no expiry date, so a server that is taken over could
  hold back new updates without `apt` noticing. An expiry date needs regular re-signing.
