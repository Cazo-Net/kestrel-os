# KDE's programs in Valcon's look

Some programs of Valcon are KDE's own. The desktop's colors and controls reach them by
themselves, but not the way their windows are laid out. This folder gives them windows like those
of Valcon's own apps, with the cards and pictures of light that [STYLE.md](../../../STYLE.md)
describes. The programs underneath stay KDE's, with all their functions, settings and shortcuts.

| Folder | Program | What is different |
| --- | --- | --- |
| `ark/` | Archive Manager | A first page with the archives that were open before. The list of an archive has whole rows and no lines, and a card beside it shows the numbers of the archive or of what is chosen. Names from Windows computers in other languages, such as Russian or Arabic, are readable |
| `gwenview/` | Image Viewer | A first page with ways to open pictures and the ones opened before, as cards. Previews, the tools at the side, messages and the bars over a picture are cards too, also on the full screen |
| `kcalc/` | Calculator | The four ways to calculate and the menu lie in one row at the top. A lit display shows the calculation and its result. The keys are cards, with the operators in the accent color |
| `kde-spectacle/` | Screenshot | A start window with the ways to take a picture or a film as cards. The finished picture stands in a card of its own, and so do the tools for marking it, also while choosing an area on the screen. A recording has the sound of the computer and, when chosen, of the microphone. It is an MP4, which phones and messengers take |

Each folder holds:

- `window.patch`: the changes to the program's own files.
- `new/`: files that are added to the program. Those under `valcon/` make the window, and the ones
  under `autotests/` or `tests/` test that everything in it still does its work.
  `kde-spectacle/new/valcon/litcard.h` draws the cards in QML.
  `filmpicture.h` beside it shows a finished film where the desktop draws without OpenGL.
  `filmsound.h` records the sound, which KDE's recorder cannot, and puts it into the film.

`build.sh` takes the source of a program from Debian, applies this and builds the package. The
tests of the program and Valcon's own run with it, except for `ark` and `gwenview`, which Debian
builds without tests. `desktop/build.sh` calls it for each folder and keeps the packages in
`output-desktop/`.

## Updates

The packages have a version just above Debian's, such as `4:25.04.0-1+~valcon1`. So Debian's present
package does not replace them, and every later one does. **After such an update the program works as
before, but it has KDE's look again**, until Valcon brings a new package of its own. That way a
security fix from Debian is never held back by a matter of looks.

To move to a newer source, change the version in `build.sh` and see whether `window.patch` still
applies.

## Work on it

Run the window's test of `ark` or `gwenview` in its unpacked and patched source, where its build
dependencies are installed:

```sh
cmake -B build -G Ninja -DBUILD_TESTING=ON -DQT_MAJOR_VERSION=6 && ninja -C build
QT_QPA_PLATFORM=offscreen LC_ALL=C.UTF-8 dbus-run-session build/bin/ark_window_test    # or gwenview_window_test
build/bin/ark_zipnames_test
```

The shapes come from `apps/native/shared/look.h` and `desktops/kde/frame/shape.h`, which all of
Valcon's own apps use too. `build.sh` copies them to `valcon/` in the program's source. Colors come
from the palette, so the windows follow the theme and the accent color at once.
