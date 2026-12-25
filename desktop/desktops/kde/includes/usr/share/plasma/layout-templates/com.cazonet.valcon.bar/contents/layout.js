// The bar of every theme, in three pieces along the lower edge. "Add Panel" brings it back.
// The falcon, which opens the Start menu, and the applications stand at the left, the clock in the
// middle, status and power at the right. Each piece is a panel as wide as what is in it.
const known = knownWidgetTypes;
function piece(alignment) {
    const panel = new Panel;
    panel.location = "bottom";
    panel.height = 60;
    panel.alignment = alignment;
    panel.lengthMode = "fit";
    panel.floating = true;
    panel.opacity = "opaque";
    panel.hiding = "dodgewindows";
    return panel;
}

const apps = piece("left");
apps.addWidget("com.cazonet.valcon.launcher");
const tasks = apps.addWidget("com.cazonet.valcon.tasks");
tasks.currentConfigGroup = ["General"];
tasks.writeConfig("launchers", [
    "io.calamares.calamares",  // the installer, only in the live system
    "firefox-esr", "org.kde.konsole", "valcon-files", "valcon-recon", "valcon-gaming", "valcon-ai", "valcon-settings",
].filter(name => applicationExists(name)).map(name => `applications:${name}.desktop`));

piece("center").addWidget("com.cazonet.valcon.clock");

const status = piece("right");
// The same room before the first icon as after the last one
const start = status.addWidget("org.kde.plasma.panelspacer");
start.currentConfigGroup = ["General"];
start.writeConfig("expanding", false);
start.writeConfig("length", 6);
if (known.includes("com.cazonet.valcon.privacy")) {
    status.addWidget("com.cazonet.valcon.privacy");
}
const tray = status.addWidget("org.kde.plasma.systemtray");
// The tray keeps its settings in a containment of its own.
const trayItems = desktopById(tray.readConfig("SystrayContainmentId"));
if (trayItems) {
    trayItems.currentConfigGroup = ["General"];
    trayItems.writeConfig("shownItems", ["org.kde.plasma.notifications"]);
    trayItems.writeConfig("iconSpacing", 4);     // as wide as in the quick panel's icons
    // The quick panel shows these, so the tray does not show them again.
    trayItems.writeConfig("hiddenItems", [
        "org.kde.plasma.networkmanagement", "org.kde.plasma.bluetooth", "org.kde.plasma.volume",
        "org.kde.plasma.brightness", "org.kde.plasma.battery",
    ]);
}
status.addWidget("com.cazonet.valcon.controls").globalShortcut = "Meta+X";
status.addWidget("com.cazonet.valcon.power");
