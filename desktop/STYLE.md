# Style guide for Valcon's apps

How an app looks at home on the Valcon desktop. The look is called Plume: warm black and ivory,
calm, with thin lines and one amber falcon. The desktop's own parts follow the same rules. Most
of it costs nothing: a Qt app that leaves its colors, font and controls alone already fits, in
all seven themes.

## Colors

Take every color from the palette of the running app, never from a fixed value. People switch
themes while an app is open, so read the palette again when it changes, and try the light
theme as well as the dark one. Qt sends `ApplicationPaletteChange` only to windows, and to
`QWidget::event()`. The widgets in them get `PaletteChange`, in `changeEvent()`.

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
| Card on a window, from its top to its bottom (on a light theme: `Base`) | 6 % to 2.5 % |
| Border of a card | 11 % |
| Line between parts, border | 11 % |
| Border of a field, or one that must be seen | 20 % |
| Under the pointer | 7 % |
| The open entry of a list or the open tab: a small card with some of the accent color | 12 % of the accent |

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

- All corners are round.
- | Part | Round |
  | --- | --- |
  | Large card at the top of a window | 18 px |
  | Card, tile | 14 px |
  | Button, field, tab, entry of a list | 8 to 10 px |
  | Switch, slider's handle | half its height |
- A thin line goes around each card, the same on all sides. No shadows, no blur, no glow.
- Windows have round corners of 12 px, except where they are maximized. The three pieces of the bar
  and all pop-ups are cards.
- Spacing in steps of 4 px: 8 between related controls, 12 between tiles, 18 inside a card and
  between cards, 36 inside the large card.
- A page is at most 1000 px wide and stays in the middle of a wide window. Longer rows are hard
  to read across.

In Python `surface.py` in `/usr/lib/valcon/` draws all of it, with colors from the palette:
`Hero`, `Tile`, `Toggle`, `Button`, `Tag` and `sheet()` for a card of your own. It also has what
pages of settings are made of: `Rows` with a `Row` for each setting, `Group` for rows with a
heading, `Columns` for such groups side by side, `Switch`, `Segments`, `Slider`, `IconButton`,
`Flow` for tiles, `Scroll` for the page and `Entry` for the list of pages. In C++ it is
`frame/shape.h`, and `Look` and `Card` in `apps/native/shared/look.h`. The widget style gives the controls of every Qt app the same shapes.

## Pictures of light

The large card at the top of an app's first page has a picture of light: the falcon of the
startup, drawn in thin lines, without a glow around them. `light/generate.py` makes the pictures while the image is
built, and `surface.Hero("strike")` shows one in the accent color of the theme. One such card
on a page, only on first pages and on empty ones, and never one that moves. `Hero("stage")` is
only the light. Draw on it what the page is about, as Customize does with the user's desktop and
terminal.

The large words in that card say what matters now, such as "Everything is fine." or "The
firewall is off.", and its main button leads to what to do about it.

In QML the card is ready to use. `warm`, from 0 to 1, lights a card in the accent color, for
the one entry that is selected or that matters most:

    import com.cazonet.valcon as Valcon

    Valcon.Card { width: 320; height: 120; radius: 14; warm: 0.2 }

An app's first page is `ui.Opening` in `apps/`: the picture, a large sentence, a quiet one, and
below them what to do first.

## Text

- Interface text is Hanken Grotesk at the size the user chose: take `QApplication::font()`, 11 pt by
  default. Don't name the font. Titles of pages have 2.3 times that size, titles of rows 1.2
  times, headings of groups 1.15 times in the accent color.
- Commands, hashes, addresses and output use the fixed-width font,
  `QFontDatabase::systemFont(QFontDatabase::FixedFont)`. In QML inside Plasma, where
  `Kirigami.Theme.fixedWidthFont` is empty, it is "JetBrains Mono".
- Write labels in sentence case, name the thing the user gets, and leave out "please" and
  exclamation marks. A button says what it does: "Start scan", not "OK".
- Quiet words have a contrast of at least 4.5 to 1. In QML that is `disabledTextColor`, or at least 75 % of the text
  color where the ground is lit, such as on a chosen row.
- Show text that comes from a file or the network as plain text (`Qt::PlainText`), never as HTML.

## Pages and rows

- A choice of looks is shown as pictures, never as a list of names: `Choices` with a `Picture` for
  each, from `choices.py`. `miniature.py` draws the whole desktop small, `miniature.theme(details,
  size)` in one of the themes, and `Keys` in `choices.py` a shortcut as keys of a keyboard.
- Put a page with pictures into `surface.Scroll`, not into Qt's own scroll area. There a scroll
  bar makes the page narrower, so the pictures and the page get lower, the bar goes away, the page
  gets higher, and so on until the app crashes.
- Each setting has a drawing in front of it, on a small square of its own.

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
go back. Among pictures, Tab goes to the chosen one, the arrow keys to the others, and Enter
chooses. The frame of the focus is only for people who use the keyboard: `Reached` in `surface.py`
does this for controls that you draw yourself.

Our apps speak English. Call `setLayoutDirection(Qt.LayoutDirection.LeftToRight)` on the
application, or else Qt turns its window around in Arabic and Hebrew.

## Icons

- A program by others always shows its own official icon. Draw icons only for Valcon's own apps. A
  security tool's icon goes into `desktops/kde/icons/brands/`, with its source and license.
- The bar, the launcher and the home screen show single-line drawings in the color of the text for
  Valcon's own apps.
  They come from [Tabler Icons](https://tabler.io/icons) (MIT) and are in
  `desktops/kde/includes/usr/share/valcon/lines/`, each as `NAME.line.svg`. Add your app to
  `apps.js` in `desktops/kde/includes/usr/lib/x86_64-linux-gnu/qt6/qml/com/cazonet/valcon/`: the
  name of its `.desktop` file, the name of the drawing, and a short name for the desktop if the full
  one is long. The build stops when the drawing is missing.
- In QML use `Valcon.LineIcon { line: "radar-2" }`. Keep `.line` in the file's name: inside
  Plasma, an icon file called `home.svg` is replaced by the icon theme's own `home`.
- Icons of actions in an app: take the theme's with `QIcon::fromTheme()` and the usual names, such
  as `document-save`, `edit-find` or `view-refresh`. They follow the text color. New ones go into
  `desktops/kde/icons/lines.py`, on a grid of 22 with a line width of 1.35.
- The icon for places that need a colored one, such as the store or a window list, is a drawing in
  ivory and sand on a dark tile, on a grid of 64. Name yours `valcon-NAME`, put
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

- The bar floats at the bottom in three pieces and always shows: the falcon, which opens the Start menu,
  with the applications beside it, the clock with the date in the middle, and the status icons with the
  power button. No name stands beside the falcon. The bar can stand at the left or right too.
- The falcon and the mark below the active application are amber (`System.Shell.mark`, the `mark` of a
  theme). Nothing else is: buttons, switches and selections have the accent color, ivory in Plume.
  The other themes do the same in their own hue: a strong color for the falcon alone, a pale one for
  buttons. Light has brown buttons. An accent color that the user picks leaves the falcon as it is.
- The Start menu opens with two columns: the pinned apps, each with what it is for, and beside them
  the user, folders and settings. "All apps" shows groups with line icons and four apps in a row. The
  search is below, beside the bar. The menu keeps its size whatever it shows.
- Whatever opens from the bar stands a little away from it, with four round corners.
- A notification has the app's icon at the left, and a line that shows how long it stays. Send yours
  with the hint `desktop-entry`, or it doesn't stay in the list behind the bell.
- A window's frame has the title in the middle and the app's icon at the left, which has the accent
  color when the window is active.
- Firefox takes the theme's colors through `common/includes/usr/share/valcon/firefox/look.css`. It styles
  Firefox's own window only, never a web page.
- Motion belongs to something the user did: an icon hops at the pointer while its app opens, and
  a minimized window flows into its icon. Nothing moves by itself.
- The names below the icons on the desktop stand on a small plate in the color of the theme, so they
  are readable on every picture.
- Apps on the desktop are links in `~/Desktop`. Don't put any there by yourself.
- The desktop file needs `Name`, `Comment`, `Icon`, `Categories` and `Keywords`. The launcher
  finds an app by its name and keywords. List the pages or tasks people look for as `Actions`,
  and the launcher finds those too.
- The window buttons are an arrow down, an arrow up (a diamond when maximized) and the X. They are
  drawn in `frame/frame.h`; the icons `window-minimize`, `window-maximize` and `window-restore` match.
- Keep the desktop's window frame, and don't draw a title bar of your own.
- Set the desktop file name in the app (`QGuiApplication::setDesktopFileName`), or the bar shows
  a second entry with a generic icon.
- An app can offer its task on the home screen under "Continue where you stopped". It writes
  `~/.local/state/valcon/continue.json` and removes it when nothing is left to do:
  `{"title": "example.com recon", "progress": 62, "text": "41 hosts found", "app": "valcon-recon"}`.
- Nothing opens over the startup screen. An app that starts with the session needs
  `X-KDE-autostart-phase=2` in its autostart file.
