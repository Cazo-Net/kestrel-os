# Decisions

What was decided about Valcon, and where that shows. Many of these stood only in a pull request or in the code.
A decision that changes is corrected here, in the same pull request that changes it. What nobody has decided yet is
at the end, so that nobody has to guess.

Collected on 26 December 2026 from the code, the documents and the merged pull requests (numbers such as #279).

## Version 0.2.0

| Decision | Where it shows |
| --- | --- |
| **0.1.0-alpha can't be updated to 0.2.0.** It was only for tests. Whoever has it installs 0.2.0 anew. Updates work from 0.2.0 on | #279, [`packaging/README.md`](../packaging/README.md) |
| **Updates of 0.2.0 and later have an address of their own**, `/apt/2` on the update server. What is published under `/apt` stays as it is | #279, `packaging/build-packages.sh` |
| **An update is the difference between two images**, not a list of commits. So the list of the released image has to be committed as `packaging/images/0.2.0.list`. Without it, no update can ever be made for that release | #279, `packaging/image-update.py` |
| **The image for users has all parts:** `TOOLS=1 AI=1 RECON=1`. An image without one of them is a trial | `packaging/README.md`, [`desktop/recon/README.md`](../desktop/recon/README.md). The website describes all three |
| **It is built with a fixed `SNAPSHOT` and `PICTURES`**, which are kept with it, because each update has to be built with the same | #183, `packaging/README.md` |
| **Plume is the look**, with one bar in place of the dock and the top bar. It comes with the images of 0.2.0, not as an update of 0.1.0-alpha | #219, [`desktop/STYLE.md`](../desktop/STYLE.md) |
| **Only the system is called Valcon.** Its apps have names of their own, and tools by others keep theirs. Commands, packages and folders keep `valcon-` | #249, `names.json` |

## The system

| Decision | Where it shows |
| --- | --- |
| Debian 13 with KDE Plasma. Linux, its firmware and the graphics drivers come from Debian's backports, with Debian's 6.12 beside them | [`desktop/graphics/README.md`](../desktop/graphics/README.md) |
| Encrypting the disk is the owner's choice and off at first. A password of any length is accepted, also for the disk | [`desktop/README.md`](../desktop/README.md), [`desktop/setup/README.md`](../desktop/setup/README.md) |
| Debian's security updates install by themselves. Valcon's own updates are offered, and the owner installs them | `desktop/README.md` |
| The assistant works offline, and asks before each command and scan. No setting turns that off | [`desktop/ai/README.md`](../desktop/ai/README.md) |
| Valcon doesn't get around a game's protection against cheating | [`desktop/gaming/README.md`](../desktop/gaming/README.md) |
| Steam, NVIDIA's driver, Caido, NetExec and Wine are not in the image. The computer gets them from their makers when the user asks | the README of each part |
| VirtualBox gets a folder and not an `.ova` file | #107, [`desktop/vm/README.md`](../desktop/vm/README.md) |
| The website and the update server are in a private repository. Valcon's own code is public under the GPL 3 | #10, #11 |

## Signing

| Decision | Where it shows |
| --- | --- |
| One key signs the updates and the downloads. Its fingerprint is in the [README](../README.md#check-a-download). Its signing part was made on 23 December 2026 and ends on 22 December 2028, so a new one has to reach installed systems before that day | `packaging/valcon-archive-keyring.pgp` |
| The private key stays with its owner: never in a repository, on the server or in a chat | README |
| CAZO publishes new versions of the tools that it packages itself, because Debian doesn't update them | #163, [`desktop/tools/README.md`](../desktop/tools/README.md) |

## Not decided yet

The first three belong before the release of 0.2.0.

- **A private way to report a weakness.** The website and the assistant's handbook promise one before the release.
  There is none: no address, no `SECURITY.md`, and GitHub's private reports are off for this repository.
- **The disk for an external SSD.** `desktop/vm/build-ssd.sh` makes it as "one more download", but the server's tools sign
  and offer three files (the ISO, VMware and VirtualBox), and the website doesn't mention it.
- **The one real laptop.** The website says that Valcon was installed on one. No result, model or date is written down.
- **The names of the apps** had only a search on the web, no check for trademarks (#249).
- **The old updates under `/apt`.** A signed list of updates is valid for 60 days. The newest is from 25 December 2026, so it
  ends around 23 February 2027. Then either it is signed again, or systems with 0.1.0-alpha get an error when they look for updates.
- **Signing NVIDIA's driver in advance.** The tools are there ([`desktop/graphics/signing/`](../desktop/graphics/signing/README.md)),
  but there is no key and Epic hasn't been asked.
