# KDE's programs in Valcon's look

Some programs of Valcon are KDE's own. The desktop's colors and controls reach them by
themselves, but not the way their windows are laid out. This folder gives them windows like those
of Valcon's own apps, with the cards and pictures of light that [STYLE.md](../../../STYLE.md)
describes. The programs underneath stay KDE's, with all their functions, settings and shortcuts.

| Folder | Program | What is different |
| --- | --- | --- |
| `kcalc/` | Calculator | The four ways to calculate and the menu lie in one row at the top. A lit display shows the calculation and its result. The keys are cards, with the operators in the accent color |
| `kde-spectacle/` | Screenshot | A start window with the ways to take a picture or a film as cards. The finished picture stands in a card of its own, and so do the tools for marking it, also while choosing an area on the screen |

Each folder holds:

- `window.patch`: the changes to the program's own files.
- `new/`: files that are added to the program. Those under `valcon/` make the window, and the ones
  under `autotests/` test that everything in it still does its work.
  `kde-spectacle/new/valcon/litcard.h` draws the cards in QML.

`build.sh` takes the source of a program from Debian, applies this and builds the package. The
tests of the program and Valcon's own run with it. `desktop/build.sh` calls it for each folder and
keeps the packages in `output-desktop/`.

## Updates

The packages have a version just above Debian's, such as `4:25.04.0-1+~valcon1`. So Debian's present
package does not replace them, and every later one does. **After such an update the program works as
before, but it has KDE's look again**, until Valcon brings a new package of its own. That way a
security fix from Debian is never held back by a matter of looks.

To move to a newer source, change the version in `build.sh` and see whether `window.patch` still
applies.

## Work on it

The shapes come from `apps/native/shared/look.h` and `desktops/kde/frame/shape.h`, which all of
Valcon's own apps use too. `build.sh` copies them to `valcon/` in the program's source. Colors come
from the palette, so the windows follow the theme and the accent color at once.
