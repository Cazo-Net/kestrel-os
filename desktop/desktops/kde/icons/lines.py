"""The names under which programs ask for a line icon, and what they get.

A drawing is a list of paths on a grid of 22. A path is a string in the text color, or a
pair of a role and a string: "faint" for the part that is switched off, "solid" for a filled
part, or "Highlight", "NegativeText", "NeutralText" and "PositiveText" for the colors of the
theme.
"""
from glyphs import (BELL, CLAPPER, GLYPHS, LAN, POINT, RADIO, RUNE, SCREEN, SHIELD, SLASH, SPEAKER, WAVES, WINDOW, panel, point,
                    ring)

G = GLYPHS
CROSS = "M5.5 5.5 L16.5 16.5 M16.5 5.5 L5.5 16.5"
CIRCLE = ring(11, 11, 7.5)
FOLDER = "M3.5 6 a1.5 1.5 0 0 1 1.5 -1.5 H8.5 L10.5 7 H17 a1.5 1.5 0 0 1 1.5 1.5 V16 a1.5 1.5 0 0 1 -1.5 1.5 H5 A1.5 1.5 0 0 1 3.5 16 Z"
OPEN = ("M3.5 17 V5.5 a1 1 0 0 1 1 -1 H8.5 L10.5 6.5 H16 a1 1 0 0 1 1 1 V9.5 "
        "M3.7 17.3 L6 10.3 a1 1 0 0 1 1 -.8 H18.5 a.8 .8 0 0 1 .8 1 L17.5 16.5 a1.4 1.4 0 0 1 -1.3 1 H4.2 Z")
FLOPPY = "M5 3.5 H14.5 L18.5 7.5 V17 a1.5 1.5 0 0 1 -1.5 1.5 H5 A1.5 1.5 0 0 1 3.5 17 V5 A1.5 1.5 0 0 1 5 3.5 Z M7 3.5 V8 H13.5 V3.5 M6.5 18.5 V12.5 H15.5 V18.5"
PENCIL = "M4 18 L5 14 L14.8 4.2 L17.8 7.2 L8 17 Z M12.6 6.4 L15.6 9.4"
EYE = "M3 11 C5.5 7 8 5.5 11 5.5 C14 5.5 16.5 7 19 11 C16.5 15 14 16.5 11 16.5 C8 16.5 5.5 15 3 11 Z" + ring(11, 11, 2.3)
CHAIN = "M9.3 12.7 L12.7 9.3 M10 6.9 L12 4.9 a3.6 3.6 0 0 1 5.1 5.1 L15.1 12 M12 15.1 L10 17.1 a3.6 3.6 0 0 1 -5.1 -5.1 L6.9 10"
TRAY = "M4 13.5 V17 a1 1 0 0 0 1 1 H17 a1 1 0 0 0 1 -1 V13.5"
LENS = G["search"]
MICROPHONE = "M11 3 a2.7 2.7 0 0 1 2.7 2.7 V10.3 a2.7 2.7 0 0 1 -5.4 0 V5.7 A2.7 2.7 0 0 1 11 3 Z M6 10 a5 5 0 0 0 10 0 M11 15 V18.5 M8.5 18.5 H13.5"
CAMERA = panel(3, 6, 11, 10) + "M14 9.5 L19 7 V15 L14 12.5"
BOX = panel(3.5, 3.5, 15, 15)
CLIPBOARD = "M8 5 H5.5 a1 1 0 0 0 -1 1 V17.5 a1 1 0 0 0 1 1 H16.5 a1 1 0 0 0 1 -1 V6 a1 1 0 0 0 -1 -1 H14 M8 3.5 H14 V6.8 H8 Z"
TURN = "M17.5 11 a6.5 6.5 0 1 1 -2 -4.7 M17.8 3.5 V7.2 H14.1"
CYCLE = "M4.6 9.5 a6.6 6.6 0 0 1 11.6 -2.8 L17.5 8 M17.5 4.2 V8 H13.7 M17.4 12.5 a6.6 6.6 0 0 1 -11.6 2.8 L4.5 14 M4.5 17.8 V14 H8.3"
PHONE = panel(6, 3, 10, 16) + point((11, 16.3))
PLANE = ("M11 3 a1.3 1.3 0 0 1 1.3 1.3 V9 L19 13 V14.6 L12.3 12.8 V16.4 L14.2 17.9 V19 L11 18.2 L7.8 19 V17.9 "
         "L9.7 16.4 V12.8 L3 14.6 V13 L9.7 9 V4.3 A1.3 1.3 0 0 1 11 3 Z")
BARS = "M3.5 14.5 H6 V18 H3.5 Z M8 11 H10.5 V18 H8 Z M12.5 7.5 H15 V18 H12.5 Z M17 4 H19.5 V18 H17 Z"
SUN = (ring(11, 11, 3.4) + "M11 3 V4.6 M11 17.4 V19 M3 11 H4.6 M17.4 11 H19 "
       "M5.35 5.35 L6.5 6.5 M15.5 15.5 L16.65 16.65 M16.65 5.35 L15.5 6.5 M6.5 15.5 L5.35 16.65")
INFO = CIRCLE + "M11 10.3 V15" + point((11, 7.3))
ASK = CIRCLE + "M8.9 9 a2.2 2.2 0 1 1 3.3 1.9 C11.4 11.4 11 11.9 11 12.7" + point((11, 15.2))
TRIANGLE = "M11 3.8 L19 17.8 H3 Z M11 9 V13" + point((11, 15.4))


def radio(bars):
    return [POINT, *RADIO[:bars], *(("faint", d) for d in RADIO[bars:])]


def battery(level, charging):
    width = 7.6 if charging else 9.2
    fill = f"M5.4 9.4 h{width * level / 100:.2f} v3.2 h{-width * level / 100:.2f} Z"
    return [panel(3, 7, width + 4.8, 8),
            ("Highlight", "M18.6 5.8 L16.6 11 H19.8 L17.8 16.2") if charging else "M19 10 V12",
            *([("solid", fill)] if level else [])]


LINES = {
    # Status in the bar
    "audio-volume-muted": [SPEAKER, "M13.5 9 L17.5 13 M17.5 9 L13.5 13"],
    "audio-volume-low": [SPEAKER, WAVES[0], ("faint", WAVES[1]), ("faint", WAVES[2])],
    "audio-volume-medium": [SPEAKER, *WAVES[:2], ("faint", WAVES[2])],
    "audio-volume-high audio-card": [SPEAKER, *WAVES],
    "microphone-sensitivity-muted mic-off": [MICROPHONE, SLASH],
    "microphone-sensitivity-low microphone-sensitivity-medium microphone-sensitivity-high mic-on mic-ready audio-input-microphone": [MICROPHONE],
    "camera-on camera-ready camera-web camera-video": [CAMERA],
    "camera-off": [CAMERA, SLASH],
    "notification-inactive notifications": [BELL, CLAPPER],
    "notification-active": [BELL, CLAPPER, "M3.2 8 a8 8 0 0 1 2 -4.2", "M18.8 8 a8 8 0 0 0 -2 -4.2"],
    "notification-progress-inactive": [BELL, CLAPPER],
    "notifications-disabled": [BELL, CLAPPER, SLASH],
    "video-display-brightness brightness-high redshift-status-day": [SUN],
    "brightness-low": [ring(11, 11, 3.4) + point((11, 5.2), (11, 16.8), (5.2, 11), (16.8, 11))],
    "redshift-status-on preferences-desktop-display-nightcolor system-suspend": [G["moon"]],
    "redshift-status-off": [("faint", G["moon"])],
    "battery-profile-powersave": [G["leaf"]],
    "speedometer battery-profile-performance kt-speed-limits": [G["gauge"]],
    "system-suspend-uninhibited": [G["moon"]],
    "system-suspend-inhibited": [G["moon"], SLASH],
    "system-suspend-hibernate": ["M11 3.5 V18.5 M4.5 7.2 L17.5 14.8 M17.5 7.2 L4.5 14.8"],
    "network-wired-activated network-wired network-connect": [*LAN],
    "network-wired-available network-wired-disconnected": [("faint", d) for d in LAN],
    "network-wired-unavailable network-unavailable network-disconnect network-offline": [SLASH, *(("faint", d) for d in LAN)],
    "network-wireless-0 network-wireless-connected-00 network-wireless-signal-none network-wireless-available "
    "network-wireless-disconnected": radio(0),
    "network-wireless-20 network-wireless-40 network-wireless-connected-20 network-wireless-connected-25 "
    "network-wireless-connected-40 network-wireless-signal-weak": radio(1),
    "network-wireless-60 network-wireless-connected-50 network-wireless-connected-60 network-wireless-signal-ok": radio(2),
    "network-wireless-80 network-wireless-100 network-wireless-connected-75 network-wireless-connected-80 network-wireless-connected-100 "
    "network-wireless-signal-good network-wireless-signal-excellent network-wireless-on network-wireless": radio(3),
    "network-wireless-off": [SLASH, ("faint", POINT), *(("faint", d) for d in RADIO)],
    "network-bluetooth network-bluetooth-activated preferences-system-bluetooth": [RUNE],
    "network-bluetooth-inactive preferences-system-bluetooth-inactive": [("faint", RUNE)],
    "network-vpn": [G["lock"]],
    "network-flightmode-on flightmode-on": [PLANE],
    "network-flightmode-off flightmode-off": [("faint", PLANE)],
    "network-wireless-hotspot": ["M11 12.5 V18.5 M8.5 18.5 H13.5", ring(11, 10.5, 2), "M6.9 14.6 a5.8 5.8 0 0 1 0 -8.2 M15.1 14.6 a5.8 5.8 0 0 0 0 -8.2",
                                 "M4.4 17 a9.2 9.2 0 0 1 0 -13 M17.6 17 a9.2 9.2 0 0 0 0 -13"],
    "network-mobile-on": [("solid", BARS)],
    "network-mobile-off": [("faint", BARS), SLASH],
    "klipper edit-paste": [CLIPBOARD, "M8 10.5 H14 M8 14 H12"],
    "update-none": [CYCLE],
    "update-low update-medium system-software-update": [G["download"]],
    "update-high": [("NeutralText", G["download"])],
    "smartphone phone kdeconnect-tray smartphoneconnected": [PHONE],

    # The session
    "system-shutdown": ["M7 5.6 a7 7 0 1 0 8 0", "M11 3 V10.5"],
    "system-reboot object-rotate-right": [TURN],
    "object-rotate-left": ["M4.5 11 a6.5 6.5 0 1 0 2 -4.7 M4.2 3.5 V7.2 H7.9"],
    "system-log-out application-exit": [G["logout"]],
    "system-lock-screen object-locked lock": [G["lock"]],
    "object-unlocked": [G["lock"].replace("a3.5 3.5 0 0 1 7 0 V10", "a3.5 3.5 0 0 1 6.7 -1.4")],
    "system-switch-user system-users group": [G["people"]],
    "user user-identity actor im-user": [G["person"]],
    "system-run": [G["prompt"]],

    # Windows, tabs and panels
    "tab-new": [BOX, "M11 7.5 V14.5 M7.5 11 H14.5"],
    "window-new": [WINDOW, "M11 7.8 V14.2 M7.8 11 H14.2"],
    "window": [G["window"]],
    "window-close tab-close dialog-close": [CROSS],
    "window-minimize": ["M5 15.5 H17"],
    "window-maximize": [panel(4.5, 4.5, 13, 13, 1)],
    "window-restore": [panel(4, 7.5, 10.5, 10.5, 1), "M7.5 7.5 V4 H18 V14.5 H14.5"],
    "window-pin": ["M8 3.5 H14 L13 9 L15.5 12 H6.5 L9 9 Z M11 12 V18.5"],
    "window-unpin": [("faint", "M8 3.5 H14 L13 9 L15.5 12 H6.5 L9 9 Z M11 12 V18.5")],
    "tab-detach window-new-tab document-open-remote": ["M9 4.5 H5 A1.5 1.5 0 0 0 3.5 6 V17 a1.5 1.5 0 0 0 1.5 1.5 H16 a1.5 1.5 0 0 0 1.5 -1.5 V13",
                                                       "M12.5 3.5 H18.5 V9.5 M18.5 3.5 L10.5 11.5"],
    "view-split-left-right": ["M4.5 4 H9 V18 H4.5 A1 1 0 0 1 3.5 17 V5 A1 1 0 0 1 4.5 4 Z", "M13 4 H17.5 a1 1 0 0 1 1 1 V17 a1 1 0 0 1 -1 1 H13 Z"],
    "view-split-top-bottom": ["M4 5 a1 1 0 0 1 1 -1 H17 a1 1 0 0 1 1 1 V9 H4 Z", "M4 13 H18 V17 a1 1 0 0 1 -1 1 H5 a1 1 0 0 1 -1 -1 Z"],
    "view-sidetree sidebar-expand-left sidebar-collapse-left view-left-close": [WINDOW, "M8.7 4.5 V17.5"],
    "sidebar-expand-right sidebar-collapse-right view-right-close": [WINDOW, "M13.3 4.5 V17.5"],
    "view-fullscreen": ["M4 8.5 V4 H8.5 M13.5 4 H18 V8.5 M18 13.5 V18 H13.5 M8.5 18 H4 V13.5"],
    "view-restore": ["M8.5 4 V8.5 H4 M18 8.5 H13.5 V4 M13.5 18 V13.5 H18 M4 13.5 H8.5 V18"],
    "application-menu open-menu": ["M4 6 H18 M4 11 H18 M4 16 H18"],
    "overflow-menu view-more": [ring(11, 5.3, .7) + ring(11, 11, .7) + ring(11, 16.7, .7)],
    "view-more-horizontal": [ring(5.3, 11, .7) + ring(11, 11, .7) + ring(16.7, 11, .7)],

    # Going places
    "go-previous arrow-left go-previous-view": ["M13.5 5 L7.5 11 L13.5 17"],
    "go-next arrow-right go-next-view": ["M8.5 5 L14.5 11 L8.5 17"],
    "valcon-enter": ["M4.5 11 H17.5 M12 5.5 L17.5 11 L12 16.5"], # the button on the lock screen
    "valcon-enter-rtl": ["M17.5 11 H4.5 M10 5.5 L4.5 11 L10 16.5"],
    "go-up arrow-up go-up-search": ["M5 13.8 L11 7.8 L17 13.8"],
    "expand": ["M6.5 8.5 L11 4 L15.5 8.5 M6.5 13.5 L11 18 L15.5 13.5"],
    "collapse": ["M6.5 4 L11 8.5 L15.5 4 M6.5 18 L11 13.5 L15.5 18"],
    "go-down arrow-down go-down-search": ["M5 8.2 L11 14.2 L17 8.2"],
    "arrow-up-double go-top go-first-view": ["M5 10.5 L11 5 L17 10.5 M5 16.5 L11 11 L17 16.5"],
    "arrow-down-double go-bottom go-last-view": ["M5 5.5 L11 11 L17 5.5 M5 11.5 L11 17 L17 11.5"],
    "arrow-left-double go-first": ["M10.5 5 L5 11 L10.5 17 M16.5 5 L11 11 L16.5 17"],
    "arrow-right-double go-last": ["M5.5 5 L11 11 L5.5 17 M11.5 5 L17 11 L11.5 17"],
    "go-parent-folder": ["M11 18 V5 M5.5 10.3 L11 4.7 L16.5 10.3"],
    "go-jump": ["M4 5 V17 M7.5 11 H18 M14.3 7.3 L18 11 L14.3 14.7"],
    "go-home": [G["house"]],

    # Working with things
    "list-add": ["M11 4.5 V17.5 M4.5 11 H17.5"],
    "list-remove": ["M4.5 11 H17.5"],
    "dialog-ok dialog-ok-apply checkmark answer-correct": ["M4.5 11.5 L9 16 L17.5 6.5"],
    "dialog-cancel process-stop edit-none": [CIRCLE, "M5.7 5.7 L16.3 16.3"],
    "edit-delete delete": [("NegativeText", G["trash"])],
    "edit-delete-remove": [("NegativeText", CROSS)],
    "edit-clear edit-clear-locationbar-rtl edit-clear-locationbar-ltr": ["M8 5 H17 a1.5 1.5 0 0 1 1.5 1.5 V15.5 a1.5 1.5 0 0 1 -1.5 1.5 H8 L3 11 Z",
                                                                         "M10 8.7 L14.6 13.3 M14.6 8.7 L10 13.3"],
    "edit-clear-history edit-clear-all": [G["brush"]],
    "configure settings-configure configure-toolbars preferences-other preferences-system-symbolic": [G["sliders"]],
    "configure-shortcuts": [G["keyboard"]],
    "edit-undo": ["M7.5 4.5 L3.5 8.5 L7.5 12.5 M3.5 8.5 H13 a4.75 4.75 0 0 1 0 9.5 H9"],
    "edit-redo": ["M14.5 4.5 L18.5 8.5 L14.5 12.5 M18.5 8.5 H9 a4.75 4.75 0 0 0 0 9.5 H13"],
    "edit-cut": [ring(6, 16, 2.2) + ring(16, 16, 2.2), "M7.3 14.2 L15 4 M14.7 14.2 L7 4"],
    "edit-copy": ["M8 6.5 H14 L17.5 10 V17.5 a1 1 0 0 1 -1 1 H8 a1 1 0 0 1 -1 -1 V7.5 a1 1 0 0 1 1 -1 Z", "M14 6.5 V10 H17.5",
                  "M4.5 14.5 V4.5 a1 1 0 0 1 1 -1 H12"],
    "edit-copy-path edit-link link insert-link": [CHAIN],
    "edit-find search system-search": [LENS],
    "edit-find-replace swap-panels": ["M5 8 H16.5 M13.2 4.7 L16.5 8 L13.2 11.3 M17 14 H5.5 M8.8 10.7 L5.5 14 L8.8 17.3"],
    "edit-move transform-move": ["M11 3.5 V18.5 M3.5 11 H18.5 M8.8 5.7 L11 3.5 L13.2 5.7 M8.8 16.3 L11 18.5 L13.2 16.3 "
                                 "M5.7 8.8 L3.5 11 L5.7 13.2 M16.3 8.8 L18.5 11 L16.3 13.2"],
    "edit-select-all": [BOX, "M7.5 11.3 L10 13.8 L14.5 8.5"],
    "edit-select edit-select-none": ["M3.5 7 V5 A1.5 1.5 0 0 1 5 3.5 H7 M9.5 3.5 H12.5 M15 3.5 H17 A1.5 1.5 0 0 1 18.5 5 V7 M18.5 9.5 V12.5 "
                                     "M18.5 15 V17 A1.5 1.5 0 0 1 17 18.5 H15 M12.5 18.5 H9.5 M7 18.5 H5 A1.5 1.5 0 0 1 3.5 17 V15 M3.5 12.5 V9.5"],
    "edit-select-invert": [BOX, "M7 15 L15 7 M7 9 V15 H13", ("faint", "M9 7 H15 V13")],
    "edit-rename": [panel(3, 7, 16, 8), "M12.5 4.5 V17.5 M10.8 4 H14.2 M10.8 18 H14.2"],
    "document-edit edit-entry": [PENCIL],
    "view-refresh folder-sync edit-reset": [CYCLE],
    "document-new": [G["page"], "M11 9.7 V14.7 M8.5 12.2 H13.5"],
    "folder-new": [FOLDER, "M11 9.7 V14.7 M8.5 12.2 H13.5"],
    "document-open document-open-folder folder-open": [OPEN],
    "document-open-recent view-history clock": [G["clock"]],
    "document-save document-save-all": [FLOPPY],
    "document-save-as": ["M14.5 3.5 L18.5 7.5 V9 M9 18.5 H5 A1.5 1.5 0 0 1 3.5 17 V5 A1.5 1.5 0 0 1 5 3.5 H14.5 M7 3.5 V8 H13.5 V3.5",
                         "M11.3 18.7 L11.9 16.1 L16.9 11.1 L18.9 13.1 L13.9 18.1 Z"],
    "document-close": [G["page"], "M8.8 10.3 L13.2 14.7 M13.2 10.3 L8.8 14.7"],
    "document-revert": ["M4.5 11 a6.5 6.5 0 1 0 2 -4.7 M4.2 3.5 V7.2 H7.9", "M11 7.5 V11 L13.5 12.8"],
    "document-print": [G["printer"]],
    "document-preview document-print-preview": [ring(12.5, 12.5, 3.7), "M15.2 15.2 L18.5 18.5 M7.5 18.5 H5 a1 1 0 0 1 -1 -1 V4.5 a1 1 0 0 1 1 -1 H11 L15 7.3"],
    "document-properties info documentinfo help-about dialog-information-symbolic": [INFO],
    "help-contents help-contextual help-hint help-faq": [ASK],
    "documentation contents": [G["book"]],
    "document-import": ["M11 4 V13 M7.5 9.7 L11 13.2 L14.5 9.7", TRAY],
    "document-export": ["M11 14 V4.5 M7.5 8 L11 4.5 L14.5 8", TRAY],
    "document-share edit-share": [G["share"]],
    "download": [G["download"]],
    "mail-attachment": ["M17.6 10.3 L10.9 17 a4.2 4.2 0 0 1 -6 -6 L11.9 4 a2.8 2.8 0 0 1 4 4 L9.1 14.8 a1.4 1.4 0 0 1 -2 -2 L13 6.9"],
    "mail-send document-send": ["M3.5 10.5 L18.5 4 L13.5 18 L10.5 12.5 Z M10.5 12.5 L18.5 4"],
    "bookmark-new": [G["bookmark"], "M11 6.3 V11.3 M8.5 8.8 H13.5"],
    "bookmarks bookmarks-organize": [G["bookmark"]],
    "rating starred": [G["star"], ("solid", G["star"])],
    "rating-half": [G["star"], ("solid", "M11 3.5 V15.4 L6.3 18 L7.3 12.7 L3.4 9 L8.7 8.4 Z")],
    "rating-unrated non-starred": [G["star"]],
    "tools-report-bug": ["M7 10 a4 4 0 0 1 8 0 V13 a4 4 0 0 1 -8 0 Z M11 9.5 V17 M8.5 6.7 L7 4.5 M13.5 6.7 L15 4.5 M7 11.5 H3.5 M15 11.5 H18.5 "
                         "M7.4 15 L4.5 17 M14.6 15 L17.5 17"],
    "tools-check-spelling": ["M3.5 13.5 L7 4.5 L10.5 13.5 M4.8 10.5 H9.2", "M9.5 16 L12.5 19 L18.5 11.5"],
    "get-hot-new-stuff tools-wizard": [G["spark"]],
    "archive-extract": [G["archive"].replace("M9 12 H13", ""), "M11 10.5 V15.7 M8.8 13.6 L11 15.8 L13.2 13.6"],
    "archive-insert archive-insert-directory": [G["archive"].replace("M9 12 H13", ""), "M11 11 V15.6 M8.7 13.3 H13.3"],
    "color-picker": ["M15 4 a2.1 2.1 0 0 1 3 3 L15.8 9.2 L12.8 6.2 Z", "M12.7 8.3 L5.5 15.5 V17 H7 L14.2 9.8"],
    "plugins": [G["package"]],
    "globe": [G["globe"]],
    "virtual-desktops": [G["desktops"]],
    "quickopen": [LENS],
    "utilities-terminal-symbolic dialog-scripts": [G["prompt"]],

    # Looking at things
    "view-list-icons view-grid": [panel(4, 4, 5.5, 5.5, 1) + panel(12.5, 4, 5.5, 5.5, 1) + panel(4, 12.5, 5.5, 5.5, 1) + panel(12.5, 12.5, 5.5, 5.5, 1)],
    "view-list-details": ["M8 5.5 H18.5 M8 11 H18.5 M8 16.5 H18.5" + point((4.2, 5.5), (4.2, 11), (4.2, 16.5))],
    "view-list-tree": ["M4 5 H11 M9.5 10.7 H18 M9.5 16.4 H18", "M5.5 7.7 V16.4 H7 M5.5 10.7 H7"],
    "view-list-text description": [G["lines"]],
    "view-preview edit-image": [G["image"]],
    "view-visible visibility password-show-on": [EYE],
    "view-hidden password-show-off": [EYE, "M4.5 17.5 L17.5 4.5"],
    "view-filter": ["M4 5 H18 L12.8 11.5 V17.5 L9.2 15.5 V11.5 Z"],
    "view-sort": ["M7 4.5 V17 M4 14 L7 17.2 L10 14 M12.5 5.5 H18.5 M12.5 10 H17 M12.5 14.5 H15.5"],
    "view-calendar view-calendar-day view-calendar-week view-calendar-month": [G["calendar"]],
    "view-group": [G["icons"]],
    "zoom-in": [LENS, "M9.5 7 V12 M7 9.5 H12"],
    "zoom-out": [LENS, "M7 9.5 H12"],
    "zoom": [LENS],
    "zoom-original": ["M5.5 6.5 L7.5 5 V17 M14.5 6.5 L16.5 5 V17" + point((11.3, 8.6), (11.3, 13.6))],
    "zoom-fit-width": [WINDOW, "M6.5 11 H15.5 M8.5 9 L6.5 11 L8.5 13 M13.5 9 L15.5 11 L13.5 13"],
    "zoom-fit-best zoom-fit-page zoom-fit-height": [WINDOW, "M7 9.8 V7.8 H9 M13 7.8 H15 V9.8 M15 12.2 V14.2 H13 M9 14.2 H7 V12.2"],
    "media-playback-start media-playback-playing": [G["play"]],
    "media-playback-pause media-playback-paused": ["M7.5 5 V17 M14.5 5 V17"],
    "media-playback-stop media-playback-stopped": [panel(5.5, 5.5, 11, 11, 1)],
    "media-record": [("NegativeText", ring(11, 11, 5))],
    "media-skip-forward": ["M5 5 L13.5 11 L5 17 Z M17 5 V17"],
    "media-skip-backward": ["M17 5 L8.5 11 L17 17 Z M5 5 V17"],
    "media-seek-forward": ["M4 5.5 L11 11 L4 16.5 Z M11 5.5 L18 11 L11 16.5 Z"],
    "media-seek-backward": ["M18 5.5 L11 11 L18 16.5 Z M11 5.5 L4 11 L11 16.5 Z"],
    "media-eject": ["M5 12.5 L11 5.5 L17 12.5 Z M5 16.5 H17"],
    "media-playlist-shuffle": ["M3.5 6.5 H6.5 L14 15.5 H18 M15.5 13 L18 15.5 L15.5 18 M3.5 15.5 H6.5 L8.6 13 M11.9 9 L14 6.5 H18 M15.5 4 L18 6.5 L15.5 9"],
    "media-playlist-repeat-song": ["M5 10 V8.5 A2.5 2.5 0 0 1 7.5 6 H17 M14.5 3.5 L17 6 L14.5 8.5 M17 12 V13.5 A2.5 2.5 0 0 1 14.5 16 H5 M7.5 13.5 L5 16 L7.5 18.5",
                                   "M10 9.8 L11.3 8.9 V13.1"],
    "media-playlist-repeat": ["M5 10 V8.5 A2.5 2.5 0 0 1 7.5 6 H17 M14.5 3.5 L17 6 L14.5 8.5 M17 12 V13.5 A2.5 2.5 0 0 1 14.5 16 H5 M7.5 13.5 L5 16 L7.5 18.5"],

    # Text and drawing
    "format-text-bold": ["M7 4.5 H11.5 a3.1 3.1 0 0 1 0 6.3 H7 Z M7 10.8 H12.3 a3.4 3.4 0 0 1 0 6.7 H7 Z"],
    "format-text-italic": ["M9.5 4.5 H15 M7 17.5 H12.5 M12.3 4.5 L9.7 17.5"],
    "format-text-underline": ["M6.5 4 V9.5 a4.5 4.5 0 0 0 9 0 V4 M5.5 17.8 H16.5"],
    "format-text-strikethrough": ["M15 7 C14.5 5 13 4.3 11 4.3 C8.5 4.3 6.8 5.6 6.8 7.5 C6.8 9.5 8.5 10.3 11 11 C13.5 11.7 15.3 12.5 15.3 14.6 "
                                  "C15.3 16.6 13.5 17.7 11 17.7 C8.7 17.7 7 16.8 6.5 14.8 M3.5 11 H18.5"],
    "format-justify-left": ["M4.5 5.5 H17.5 M4.5 9.2 H12 M4.5 12.9 H17.5 M4.5 16.6 H12"],
    "format-justify-center": ["M4.5 5.5 H17.5 M7 9.2 H15 M4.5 12.9 H17.5 M7 16.6 H15"],
    "format-justify-right": ["M4.5 5.5 H17.5 M10 9.2 H17.5 M4.5 12.9 H17.5 M10 16.6 H17.5"],
    "draw-freehand": ["M4 16 C7 6 9 6 10.5 11 C12 16 14 15 18 6"],
    "draw-arrow": ["M5 17 L17 5 M9.5 5 H17 V12.5"],
    "draw-line": ["M5 17 L17 5"],
    "draw-rectangle": [panel(4, 5.5, 14, 11, 1)],
    "draw-ellipse": [CIRCLE],
    "draw-text insert-text": ["M5 7.3 V4.5 H17 V7.3 M11 4.5 V17.5 M8.5 17.5 H13.5"],
    "draw-highlight draw-brush": [G["brush"]],
    "transform-crop": ["M6.5 3 V15.5 H19 M3 6.5 H15.5 V19"],
    "view-barcode-qr": [panel(4, 4, 5, 5, .5) + panel(13, 4, 5, 5, .5) + panel(4, 13, 5, 5, .5), "M13 13 H15 V15 M18 13 V15 M13 18 H15" + point((17.8, 17.8))],

    # Drives and machines
    "drive-harddisk drive-harddisk-root drive-partition drive-multidisk drive": [G["disk"]],
    "drive-removable-media drive-removable-media-usb drive-removable-media-usb-pendrive media-flash-memory-stick device-notifier":
        [panel(6.5, 8, 9, 10.5), "M8.5 8 V3.5 H13.5 V8" + point((10, 5.8), (12, 5.8))],
    "media-optical media-optical-data media-optical-audio media-optical-video drive-optical": [G["disc"]],
    "computer": [G["screen"]],
    "computer-laptop": [panel(4.5, 5, 13, 9), "M2.5 17.5 H19.5"],
    "video-television": [panel(3, 7, 16, 10.5), "M7.7 3.5 L11 7 L14.3 3.5"],
    "video-display monitor": [SCREEN, "M11 14.5 V18 M7.5 18 H14.5"],
    "printer": [G["printer"]],
    "input-keyboard keyboard-layout input-keyboard-virtual-on input-keyboard-virtual": [G["keyboard"]],
    "input-keyboard-virtual-off": [G["keyboard"], SLASH],
    "input-keyboard-brightness input-keyboard-color": [panel(3.5, 11, 15, 7), "M7 14.5 H15 M11 3.5 V7.5 M5.8 4.8 L7.7 8 M16.2 4.8 L14.3 8"],
    "input-mouse": [G["mouse"]],
    "input-touchpad": [G["touchpad"]],
    "input-tablet": [G["pen"]],
    "input-gamepad input-gaming": [G["gamepad"]],
    "audio-headphones audio-headset": ["M4 13.5 V11 a7 7 0 0 1 14 0 V13.5", panel(3.5, 12.5, 3.5, 6, 1) + panel(15, 12.5, 3.5, 6, 1)],

    # Messages
    "dialog-error data-error state-error": [("NegativeText", CIRCLE), ("NegativeText", "M8.2 8.2 L13.8 13.8 M13.8 8.2 L8.2 13.8")],
    "dialog-warning data-warning state-warning": [("NeutralText", TRIANGLE)],
    "dialog-information data-information state-information": [("Highlight", INFO)],
    "dialog-question": [("Highlight", ASK)],
    "dialog-positive data-success state-ok task-complete": [("PositiveText", CIRCLE), ("PositiveText", "M7.5 11.3 L10 13.8 L14.6 8.6")],
    "dialog-password password-copy": [G["key"]],
    "security-high": [("PositiveText", G["shield"])],
    "security-medium": [("NeutralText", SHIELD + "M11 7.3 V11.5" + point((11, 14.5)))],
    "security-low": [("NegativeText", SHIELD + "M8.8 8.5 L13.2 12.9 M13.2 8.5 L8.8 12.9")],
}
for step in range(0, 101, 10):
    names = [f"battery-{step:03}"] + {0: ["battery-empty"], 10: ["battery-caution"], 20: ["battery-low"], 60: ["battery-good"],
                                      100: ["battery-full"]}.get(step, [])
    LINES[" ".join(names)] = battery(step, False)
    LINES[" ".join(f"{name}-charging" for name in names)] = battery(step, True)
LINES["battery-missing"] = [("faint", panel(3, 7, 14, 8)), ("faint", "M19 10 V12")]
