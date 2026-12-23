# Screenshots without 3D graphics

KWin 6.3 takes screenshots with an effect that only loads with OpenGL. In a virtual machine without
3D graphics, Valcon draws with `KWIN_COMPOSE=Q`, and Spectacle then ended as soon as it started.
This effect loads in that case and offers the same D-Bus interface, so every program that uses it
works. With 3D graphics it stays unloaded and KWin's own does the work.

- The plugin file is called `screenshot`, like KWin's own effect, because Spectacle asks KWin for an
  effect of that name. At its start KWin tries both. `loadEffect screenshot` over D-Bus finds only
  KWin's own.
- `screenshotdbusinterface2.*` and `org.kde.KWin.ScreenShot2.xml` are copies from KWin 6.3.6, with
  its check of which program may take screenshots. Compare them when Debian gets a new KWin.
- The effect is compiled for the exact KWin version, as `rescue/` is.
- Nothing is taken while the screen is locked.
- Recording and sharing the screen still need 3D graphics. KWin's part for that refuses otherwise.
- `/etc/xdg/spectaclerc` makes Spectacle copy and save each picture.
