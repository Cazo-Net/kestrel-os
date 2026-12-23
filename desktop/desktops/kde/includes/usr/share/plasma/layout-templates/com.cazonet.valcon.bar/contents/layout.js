// The two bars of every theme. "Add Panel" brings them back.
// The one at the top always shows, so that the falcon, which opens the Start menu, is easy to find:
// the falcon, the clock in the middle, status and power on the right.
const known = knownWidgetTypes;
const top = new Panel;
top.location = "top";
top.height = 30;
top.floating = false;
top.opacity = "opaque";
top.hiding = "none";
top.addWidget("com.cazonet.valcon.launcher");
top.addWidget("org.kde.plasma.panelspacer");
top.addWidget("com.cazonet.valcon.clock");
top.addWidget("org.kde.plasma.panelspacer");
if (known.includes("com.cazonet.valcon.privacy")) {
    top.addWidget("com.cazonet.valcon.privacy");
}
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

// The one at the bottom floats and holds the applications. It makes room for windows.
const dock = new Panel;
dock.location = "bottom";
dock.height = 68;
dock.alignment = "center";
dock.lengthMode = "fit";
dock.floating = true;
dock.opacity = "opaque";
dock.hiding = "dodgewindows";
const tasks = dock.addWidget("com.cazonet.valcon.tasks");
tasks.currentConfigGroup = ["General"];
tasks.writeConfig("launchers", [
    "io.calamares.calamares",  // the installer, only in the live system
    "firefox-esr", "org.kde.konsole", "valcon-files", "valcon-customize", "valcon-ai", "valcon-settings",
].filter(name => applicationExists(name)).map(name => `applications:${name}.desktop`));
