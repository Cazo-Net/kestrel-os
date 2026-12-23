# Recording and sharing the screen without 3D graphics

KWin 6.3 gives other programs a live picture of the screen only while it draws with OpenGL. In a
virtual machine without 3D graphics, Valcon draws with `KWIN_COMPOSE=Q`, and every recording and
every shared screen ended with "OpenGL compositing is required for screencasting". This effect
loads in that case and offers the same Wayland protocol, so Spectacle, browsers and call apps work,
and KDE's question what to share shows small pictures. With 3D graphics it stays unloaded and
KWin's own part does the work.

- KWin's own part must stay off meanwhile, or the protocol would be there twice. That is
  `screencastEnabled` in `../includes/usr/share/valcon/without-3d/kwinrc`.
- `screencast.cpp` is what a stream shows. A screen or an area is copied from what KWin has just
  painted, only where it changed. A window is drawn on its own, so nothing in front of it is in the
  picture.
- `stream.cpp` is the PipeWire stream. It is made after KWin 6.3.6's, without its paths for graphics
  cards: the pictures go through shared memory. `pipewirecore.*` is a copy from there. Compare them
  when Debian gets a new KWin.
- Each picture is sent whole, also when only the pointer moved, because KDE's recorder leaves out a
  buffer without a picture, and the pointer with it.
- Which program may use the protocol is KWin's decision, as before: KDE's own, and all others only
  through the question what to share.
- While the screen is locked, a shared screen stands still.
- When a screen gets another size, its stream ends. A window's stream follows the window.
- The effect is compiled for the exact KWin version, as `rescue/` is.
