.pragma library

// Line icons and short names for the bar, the launcher and the home screen. The keys are the names
// of .desktop files. An application that is not here shows its own icon and its full name. Only
// Valcon's own applications have a line icon: programs by others always show their own.
const lines = {
    "valcon-ai": "sparkles",
    "valcon-recon": "radar-2",
    "valcon-bounty": "bug",
    "valcon-inspector": "file-search",
    "valcon-vault": "notes",
    "valcon-netscan": "network",
    "valcon-monitor": "activity",
    "valcon-camera": "video",
    "valcon-files": "folder",
    "valcon-editor": "code",
    "valcon-security": "shield-lock",
    "valcon-privacy": "spy",
    "valcon-private-browser": "eye-off",
    "valcon-client": "briefcase",
    "valcon-phone": "device-mobile",
    "valcon-sandbox": "flask",
    "valcon-store": "shopping-bag",
    "valcon-settings": "settings",
    "valcon-customize": "palette",
    "valcon-backup": "history",
    "valcon-move": "transfer-in",
    "valcon-storage": "device-usb",
    "valcon-shortcuts": "keyboard",
    "valcon-welcome": "compass",
    "valcon-first-start": "rocket",
    "valcon-rescue": "refresh",
    "valcon-gaming": "device-gamepad-2",
    "valcon-graphics": "cube",
    "io.calamares.calamares": "disc",
};
const names = {
    "org.kde.konsole": "Terminal",
    "firefox-esr": "Firefox",
    "firefox": "Firefox",
    "org.kde.dolphin": "Files",
    "valcon-ai": "Hakyon",
    "valcon-recon": "Nazron",
    "valcon-bounty": "Bug bounty",
    "valcon-inspector": "Fahson",
    "valcon-vault": "Lokron",
    "valcon-settings": "Settings",
    "valcon-customize": "Customize",
    "valcon-store": "Matjon",
    "valcon-netscan": "Shabkon",
    "valcon-monitor": "Task Monitor",
    "valcon-camera": "Lakton",
    "valcon-security": "Security",
    "valcon-backup": "Nuskon",
    "valcon-move": "Move",
    "valcon-files": "Darjon",
    "valcon-editor": "Kalmon",
    "valcon-gaming": "Gaming",
    "valcon-storage": "USB Storage",
    "valcon-sandbox": "Ramlon",
    "valcon-welcome": "Welcome Tour",
    "valcon-shortcuts": "Shortcuts",
    "io.calamares.calamares": "Install",
    "systemsettings": "Settings",
    "org.kde.gwenview": "Photos",
    "org.kde.okular": "Reader",
    "org.kde.partitionmanager": "Partitions",
    "org.kde.skanpage": "Scan",
    "org.kde.ark": "Archives",
    "org.kde.spectacle": "Screenshot",
    "org.kde.plasma-systemmonitor": "Monitor",
    "org.kde.kinfocenter": "About",
};

// What the usual applications of the Start menu are for, in a few words. The others show what their .desktop file says.
const purposes = {
    "firefox-esr": "Browser",
    "firefox": "Browser",
    "org.kde.konsole": "Type commands",
    "valcon-ai": "Ask, on this computer only",
    "valcon-recon": "Find and check targets",
    "valcon-bounty": "Start from a program",
    "valcon-gaming": "Steam, Epic and game mode",
    "valcon-files": "Folders, disks and servers",
    "valcon-store": "Get and update apps",
    "valcon-monitor": "What the computer does",
    "valcon-editor": "Text and code",
    "valcon-vault": "Notes, encrypted",
    "valcon-inspector": "Is this file safe?",
    "valcon-settings": "Everything about Valcon",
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

function purpose(app, full) {
    return purposes[id(app)] ?? full;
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
