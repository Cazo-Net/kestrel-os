// Slim bar along the top: menu, clock in the centre, status and power on the right.
const top = new Panel;
top.location = "top";
top.height = 2 * Math.round(gridUnit * 1.6 / 2);
top.floating = false;
top.hiding = "autohide";   // until the pointer touches the top edge

top.addWidget("com.cazonet.valcon.launcher");
top.addWidget("org.kde.plasma.panelspacer");
const clock = top.addWidget("com.cazonet.valcon.clock");
clock.currentConfigGroup = ["Appearance"];
clock.writeConfig("dateDisplayFormat", "BesideTime");
clock.writeConfig("dateFormat", "custom");
clock.writeConfig("customDateFormat", "ddd, MMM d");
clock.writeConfig("autoFontAndSize", false);
clock.writeConfig("fontFamily", "Inter");
clock.writeConfig("fontSize", 11);
clock.writeConfig("fontWeight", 500);
top.addWidget("org.kde.plasma.panelspacer");
top.addWidget("com.cazonet.valcon.privacy");
const tray = top.addWidget("org.kde.plasma.systemtray");
// The tray keeps its settings in a containment of its own.
const trayItems = desktopById(tray.readConfig("SystrayContainmentId"));
if (trayItems) {
    trayItems.currentConfigGroup = ["General"];
    trayItems.writeConfig("shownItems", ["org.kde.plasma.notifications", "org.kde.kscreen"]);
    // The quick panel shows these, so the tray does not show them again.
    trayItems.writeConfig("hiddenItems", [
        "org.kde.plasma.networkmanagement", "org.kde.plasma.bluetooth", "org.kde.plasma.volume",
        "org.kde.plasma.brightness", "org.kde.plasma.battery",
    ]);
}
top.addWidget("com.cazonet.valcon.controls").globalShortcut = "Meta+X";
const power = top.addWidget("org.kde.plasma.lock_logout");
power.currentConfigGroup = ["General"];
power.writeConfig("show_lockScreen", false);
power.writeConfig("show_requestLogoutScreen", false);
power.writeConfig("show_requestShutDown", true);

// Floating dock at the bottom.
const dock = new Panel;
dock.location = "bottom";
dock.height = 2 * Math.round(gridUnit * 3.8 / 2);
dock.alignment = "center";
dock.lengthMode = "fit";
dock.floating = true;
dock.hiding = "dodgewindows";
const launchers = [
    "io.calamares.calamares",  // the installer, only in the live system
    "firefox-esr", "org.kde.konsole", "org.kde.dolphin", "valcon-customize", "valcon-ai", "valcon-settings",
].filter(name => !["io.calamares.calamares", "valcon-ai"].includes(name) || applicationExists(name));
const tasks = dock.addWidget("org.kde.plasma.icontasks");
tasks.currentConfigGroup = ["General"];
tasks.writeConfig("launchers", launchers.map(name => "applications:" + name + ".desktop"));

for (const desktop of desktops()) {
    desktop.wallpaperPlugin = "org.kde.image";
    desktop.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    desktop.writeConfig("Image", "file:///usr/share/wallpapers/@WALLPAPER@/");
}
