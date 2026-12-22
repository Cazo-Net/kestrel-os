.pragma library

// Line icons and short names for the bar, the launcher and the home screen. The keys are the names
// of .desktop files. An application that is not here shows its own icon and its full name.
const lines = {
    "org.kde.konsole": "terminal-2",
    "firefox-esr": "world",
    "firefox": "world",
    "chromium": "world",
    "org.kde.dolphin": "folder",
    "valcon-ai": "sparkles",
    "valcon-recon": "radar-2",
    "valcon-inspector": "file-search",
    "valcon-vault": "notes",
    "valcon-network": "network",
    "valcon-monitor": "activity",
    "valcon-files": "folder",
    "valcon-editor": "code",
    "valcon-security": "shield-lock",
    "valcon-privacy": "spy",
    "valcon-private-browser": "eye-off",
    "valcon-client": "briefcase",
    "valcon-store": "download",
    "valcon-settings": "settings",
    "valcon-customize": "palette",
    "valcon-backup": "history",
    "valcon-storage": "device-usb",
    "valcon-shortcuts": "keyboard",
    "valcon-welcome": "compass",
    "valcon-first-start": "rocket",
    "valcon-gaming": "device-gamepad-2",
    "io.calamares.calamares": "disc",
    "systemsettings": "settings",
    "org.kde.plasma-systemmonitor": "activity",
    "org.kde.kinfocenter": "info-circle",
    "org.kde.kmenuedit": "list-details",
    "org.kde.drkonqi.coredump.gui": "alert-triangle",
    "org.kde.ark": "file-zip",
    "org.kde.gwenview": "photo",
    "org.kde.kate": "code",
    "org.kde.kwrite": "code",
    "org.kde.kcalc": "calculator",
    "org.kde.okular": "book",
    "org.kde.spectacle": "screenshot",
    "org.kde.plasma.emojier": "mood-smile",
    "vim": "terminal",
    "org.mozilla.Thunderbird": "mail",
    "thunderbird": "mail",
    "org.kde.merkuro.calendar": "calendar",
    "org.kde.korganizer": "calendar",
    "libreoffice-startcenter": "files",
    "libreoffice-writer": "file-text",
    "libreoffice-calc": "table",
    "libreoffice-impress": "presentation",
    "libreoffice-draw": "vector",
    "libreoffice-base": "database",
    "libreoffice-math": "math-function",
    "gimp": "brush",
    "org.kde.krita": "brush",
    "org.inkscape.Inkscape": "vector-bezier",
    "org.kde.elisa": "music",
    "org.kde.haruna": "player-play",
    "mpv": "player-play",
    "vlc": "player-play",
    "org.kde.kdenlive": "movie",
    "com.obsproject.Studio": "video",
    "audacity": "wave-sine",
    "steam": "device-gamepad-2",
    "virt-manager": "server-2",
    "org.wireshark.Wireshark": "wave-square",
};
const names = {
    "org.kde.konsole": "Terminal",
    "firefox-esr": "Web",
    "firefox": "Web",
    "org.kde.dolphin": "Files",
    "valcon-ai": "Valcon AI",
    "valcon-recon": "Recon",
    "valcon-inspector": "Inspector",
    "valcon-vault": "Notes",
    "valcon-settings": "Settings",
    "valcon-customize": "Customize",
    "valcon-store": "Software",
    "io.calamares.calamares": "Install",
    "systemsettings": "Settings",
    "org.kde.kate": "Editor",
    "org.kde.gwenview": "Photos",
    "org.kde.okular": "Reader",
    "org.kde.ark": "Archives",
    "org.kde.spectacle": "Screenshot",
    "org.kde.plasma-systemmonitor": "Monitor",
    "org.kde.kinfocenter": "About",
};

function id(app) {
    return String(app ?? "").replace(/^applications:/, "").replace(/\.desktop$/, "");
}
function line(app) {
    return lines[id(app)] ?? "";
}
function name(app, full) {
    return names[id(app)] ?? full;
}

// The line icon for a file, by the end of its name.
const kinds = {
    "photo": /\.(png|jpe?g|gif|webp|svg|bmp|tiff?|heic|avif)$/i,
    "movie": /\.(mp4|mkv|webm|avi|mov)$/i,
    "music": /\.(mp3|ogg|opus|flac|wav|m4a)$/i,
    "table": /\.(ods|xlsx?|csv|tsv)$/i,
    "presentation": /\.(odp|pptx?)$/i,
    "file-zip": /\.(zip|7z|rar|tar|gz|xz|zst|bz2)$/i,
    "code": /\.(py|js|ts|c|cpp|h|rs|go|sh|html|css|json|xml|ya?ml|toml|qml)$/i,
    "book": /\.(pdf|epub)$/i,
    "file-text": /\.(odt|docx?|rtf|txt|md)$/i,
};
function file(name) {
    return Object.keys(kinds).find(kind => kinds[kind].test(name)) ?? "file";
}
