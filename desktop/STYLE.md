# Style guide for Valcon's apps

How an app looks at home on the Valcon desktop. The desktop's own parts follow the same rules.
Most of it costs nothing: a Qt app that leaves its colors, font and controls alone already
fits, in all six themes.

## Colors

Take every color from the palette of the running app, never from a fixed value. People switch
themes while an app is open, so read the palette again when it changes
(`QEvent::ApplicationPaletteChange`), and try the light theme as well as the dark one.

| Use | Palette role |
| --- | --- |
| Background of a window | `Window` |
| Background of lists, fields and terminals | `Base` |
| Text | `WindowText` |
| Less important text | `PlaceholderText` |
| Accent: selection, progress, the main button | `Highlight` |
| Text on the accent | `HighlightedText` |

For cards, lines and hover, lay the text color over the background at a low opacity. That works
on dark and light alike.

| Layer | Opacity of the text color |
| --- | --- |
| Card, plain button | 7 % |
| Border | 12 to 16 % |
| Hover | 13 % |
| Pressed | 16 % |

The accent is for what matters on a page. Use it for one button per page, for the selection and
for progress, not for headings or decoration.

Severities have fixed colors, the same in every app and report. Always show the word too,
because not everyone can tell the colors apart.

| Severity | Color | Text on it |
| --- | --- | --- |
| Critical | `#DC3C3D` | white |
| High | `#F18A59` | `#14100A` |
| Medium | `#FBB315` | `#14100A` |
| Low | `#4C8FD6` | white |
| Info | `#8E9BAD` | `#14100A` |

## Text

- Interface text is Inter at the size the user chose: take `QApplication::font()`, 11 pt by
  default. Page titles are 1.7 times that and semibold, headings on cards 1.2 times and semibold,
  notes 0.8 times.
- Commands, hashes, addresses and output use the fixed-width font,
  `QFontDatabase::systemFont(QFontDatabase::FixedFont)`.
- Write labels in sentence case, name the thing the user gets, and leave out "please" and
  exclamation marks. A button says what it does: "Start scan", not "OK".
- Show text that comes from a file or the network as plain text (`Qt::PlainText`), never as HTML.

## Shapes

- Corners: 10 px for cards and pop-ups, 7 px for buttons and fields, 6 px for rows in a list.
- Borders are 1 px. No shadows inside a window.
- Spacing in steps of 4 px: 8 between related controls, 16 inside a card, 24 around a page.

## Controls

Use Qt's standard widgets and don't restyle them. The Valcon widget style draws buttons, fields,
check boxes, tabs, menus, lists, scroll bars and progress bars, and follows the theme. A style
sheet on a standard control switches that off, so keep style sheets to your own cards. Mark the
main button with `setDefault(true)` and it gets the accent color.

Everything works with the keyboard: a sensible tab order, a visible focus, and Escape to close or
go back.

## Icons

- App icon: a drawing in white with one amber part, on a dark rounded tile. They are drawn in
  `desktops/kde/icons/apps.py` on a grid of 64, so that all of them match. Name yours
  `valcon-NAME`.
- Icons in the app: take the theme's line icons with `QIcon::fromTheme()` and the usual names,
  such as `document-save`, `edit-find` or `view-refresh`. They follow the text color. New ones go
  into `desktops/kde/icons/lines.py`, on a grid of 22 with a line width of 1.35.
- Pictures that carry a meaning need a text beside them.

## Movement

Short and only where something changes: 120 ms for hover, 180 ms for something that opens. No
loops except progress. Users can turn animations off: then `QStyle::SH_Widget_Animation_Duration`
is 0, and everything changes at once.

## Parts of the desktop

- The desktop file needs `Name`, `Comment`, `Icon`, `Categories` and `Keywords`. The launcher
  finds an app by its name and keywords. List the pages or tasks people look for as `Actions`,
  and the launcher finds those too.
- Set the desktop file name in the app (`QGuiApplication::setDesktopFileName`), or the dock shows
  a second, generic icon.
- Nothing opens over the startup screen. An app that starts with the session needs
  `X-KDE-autostart-phase=2` in its autostart file.
