# Style guide for Valcon's apps

How an app looks at home on the Valcon desktop. The look is called Talon: dark, flat and
square, with one corner cut off. The desktop's own parts follow the same rules. Most of it
costs nothing: a Qt app that leaves its colors, font and controls alone already fits, in all
six themes.

## Colors

Take every color from the palette of the running app, never from a fixed value. People switch
themes while an app is open, so read the palette again when it changes, and try the light
theme as well as the dark one. Qt sends `ApplicationPaletteChange` to `QWidget::event()`,
not to `changeEvent()`.

| Use | Palette role |
| --- | --- |
| Background of a window | `Window` |
| Background of lists, fields and terminals | `Base` |
| Text | `WindowText` |
| Less important text | `PlaceholderText` |
| Accent: selection, progress, the main button | `Highlight` |
| Text on the accent | `HighlightedText` |

For lines, cards and hover, lay the text color over the background. That works on dark and
light alike.

| Layer | Share of the text color |
| --- | --- |
| Card, strip or sheet on a window | 1.2 % |
| Line between parts, border | 11 % |
| Border of a field, or one that must be seen | 20 % |
| Under the pointer | 7 % |
| Selected row, with a 3 px line in the accent color at its left | 9 % |

The accent is for what matters on a page: one button, the selection, progress and the headings
of groups. It is not decoration.

Severities have fixed colors, the same in every app and report. Always show the word too,
because not everyone can tell the colors apart.

| Severity | Color | Text on it |
| --- | --- | --- |
| Critical | `#DC3C3D` | white |
| High | `#F18A59` | `#14100A` |
| Medium | `#FBB315` | `#14100A` |
| Low | `#4C8FD6` | white |
| Info | `#8E9BAD` | `#14100A` |

## Shapes

- Corners are square: windows, cards, fields, buttons, menus, pictures.
- The mark of Valcon is one corner cut off at 45 degrees, the lower right one. Use it once in a
  view, on what matters most there: 16 px on the selected entry of a bar, 20 px on the main
  button, 22 px on a strip, 90 px on a sheet as high as the display.
- Borders are 1 px. No shadows inside a window, no blur, no gradients.
- Spacing in steps of 4 px: 8 between related controls, 16 inside a card, 28 around a page.

In QML the cut corner is ready to use:

    import com.cazonet.valcon as Valcon

    Valcon.Cut { width: 120; height: 44; corner: 20; color: Kirigami.Theme.highlightColor }

## Text

- Interface text is Saira at the size the user chose: take `QApplication::font()`, 11 pt by
  default. Don't name the font. Titles of pages have 2.3 times that size, titles of rows 1.2
  times, headings of groups 1.15 times in the accent color.
- Commands, hashes, addresses and output use the fixed-width font,
  `QFontDatabase::systemFont(QFontDatabase::FixedFont)`. In QML inside Plasma, where
  `Kirigami.Theme.fixedWidthFont` is empty, it is "JetBrains Mono".
- Write labels in sentence case, name the thing the user gets, and leave out "please" and
  exclamation marks. A button says what it does: "Start scan", not "OK".
- Show text that comes from a file or the network as plain text (`Qt::PlainText`), never as HTML.

## Pages and rows

An app with several pages has their list at the left, 196 px wide, with rows of 44 px: a line
icon of 20 px and the name. A page of settings has one setting per row of 66 px: its title, a
quiet line that explains it, and the control at the right end. A line separates the rows. A
switch is a square of 46 by 24 px with a knob of 18 px.

Windows snap side by side, so an app gets about 620 px on a laptop. Everything must fit there.
With three windows, two of them share a column, and each is only about 360 px high there. A layout
then presses fields and wrapped text together, so put such a page in `ui.Scroll` of `valcon_apps`.

## Controls

Use Qt's standard widgets and don't restyle them. The Valcon widget style draws buttons, fields,
check boxes, tabs, menus, lists, scroll bars and progress bars, and follows the theme. A style
sheet on a standard control switches that off, so keep style sheets to your own cards. Mark the
main button with `setDefault(true)` and it gets the accent color.

Everything works with the keyboard: a sensible tab order, a visible focus, and Escape to close or
go back.

## Icons

- The bar, the launcher and the home screen show single-line drawings in the color of the text.
  They come from [Tabler Icons](https://tabler.io/icons) (MIT) and are in
  `desktops/kde/includes/usr/share/valcon/lines/`, each as `NAME.line.svg`. Add your app to
  `apps.js` in `desktops/kde/includes/usr/lib/x86_64-linux-gnu/qt6/qml/com/cazonet/valcon/`: the
  name of its `.desktop` file, the name of the drawing, and a short name for the bar if the full
  one is long. The build stops when the drawing is missing.
- In QML use `Valcon.LineIcon { line: "radar-2" }`. Keep `.line` in the file's name: inside
  Plasma, an icon file called `home.svg` is replaced by the icon theme's own `home`.
- Icons of actions in an app: take the theme's with `QIcon::fromTheme()` and the usual names, such
  as `document-save`, `edit-find` or `view-refresh`. They follow the text color. New ones go into
  `desktops/kde/icons/lines.py`, on a grid of 22 with a line width of 1.35.
- The icon for places that need a colored one, such as the store or a window list, is a drawing in
  white and amber on a dark tile with a cut corner, on a grid of 64. Name yours `valcon-NAME`, put
  it into your part's `includes/usr/share/icons/hicolor/scalable/apps/`, and copy the tile, its
  first path, from `art/client.svg`.
- Pictures that carry a meaning need a text beside them.

## Movement

Short and only where something changes: 120 ms for hover, 160 ms for something that opens. Things
slide in at full opacity, because fading is slow without 3D graphics. No loops except progress,
and nothing moves while nothing happens. Users can turn animations off: then
`QStyle::SH_Widget_Animation_Duration` is 0, and everything changes at once.

## Drawing without 3D graphics

In many virtual machines the processor draws everything. Then shaders and Qt's `MultiEffect` draw
nothing, and big areas that change cost the most. Redraw only what changed, turn a `Canvas` into
something still, and look at your app once with `QT_QUICK_BACKEND=software`.

## Parts of the desktop

- The desktop file needs `Name`, `Comment`, `Icon`, `Categories` and `Keywords`. The launcher
  finds an app by its name and keywords. List the pages or tasks people look for as `Actions`,
  and the launcher finds those too.
- Keep the desktop's window frame, and don't draw a title bar of your own.
- Set the desktop file name in the app (`QGuiApplication::setDesktopFileName`), or the bar shows
  a second entry with a generic icon.
- An app can offer its task on the home screen under "Continue where you stopped". It writes
  `~/.local/state/valcon/continue.json` and removes it when nothing is left to do:
  `{"title": "example.com recon", "progress": 62, "text": "41 hosts found", "app": "valcon-recon"}`.
- Nothing opens over the startup screen. An app that starts with the session needs
  `X-KDE-autostart-phase=2` in its autostart file.
