# Programs that open sooner

Qt loads KDE's theme and its window style into every program. Together with the icons they cost a small
program like the calculator more than half of the time until its window showed, most of it for libraries
that the program never used. `build.sh` builds the three packages with one patch each:

| Package | Patch |
| --- | --- |
| `breeze` | The window style no longer loads Qt Quick and Kirigami |
| `plasma-integration` | The parts for files (KIO) and for Qt Quick are plugins of their own, loaded with a program that uses them, or for the first file dialog |
| `kf6-kiconthemes` | The first SVG icon loads one picture plugin, not all thirty |

It also builds `xdg-desktop-portal-kde`, which shows the file dialogs of Firefox and of apps from Flathub. When a
program named no folder, the dialog for saving started in `/`, where nobody may save: "Save to PDF" in Firefox
then saved nothing and said nothing. Now it starts where the program saved last, or in the documents. Firefox
uses this dialog because `common/includes/usr/lib/firefox-esr/valcon.cfg` says so.

Programs in Python also read Qt for Python's own files from a folder of compiled files, see
`apps/includes/usr/lib/valcon-apps/pyside-start`.

An update from Debian replaces a package. Programs then work as before and only open more slowly; bring
the patch to the new version and raise the versions in `build.sh`.
