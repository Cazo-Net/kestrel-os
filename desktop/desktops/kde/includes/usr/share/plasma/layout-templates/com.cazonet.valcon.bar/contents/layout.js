// The bar at the left edge: the falcon, applications with their names, desks, status and clock.
// It always shows, so that the falcon, the start button, is easy to find. Settings and Customize can
// hide it until the mouse reaches the edge. Every theme starts with it, and "Add Panel" brings it back.
const known = knownWidgetTypes;
const bar = new Panel;
bar.location = "left";
bar.height = 84;
bar.lengthMode = "fill";
bar.floating = false;
bar.opacity = "opaque";
bar.hiding = "none";

bar.addWidget("com.cazonet.valcon.launcher");
const tasks = bar.addWidget("com.cazonet.valcon.tasks");
tasks.currentConfigGroup = ["General"];
tasks.writeConfig("launchers", [
    "io.calamares.calamares",  // the installer, only in the live system
    "org.kde.konsole", "valcon-recon", "firefox-esr", "valcon-files", "valcon-ai", "valcon-vault",
].filter(name => applicationExists(name)).map(name => `applications:${name}.desktop`));
bar.addWidget("com.cazonet.valcon.desks");
bar.addWidget("org.kde.plasma.panelspacer");
if (known.includes("com.cazonet.valcon.privacy")) {
    bar.addWidget("com.cazonet.valcon.privacy");
}
const tray = bar.addWidget("org.kde.plasma.systemtray");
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
bar.addWidget("com.cazonet.valcon.controls").globalShortcut = "Meta+X";
bar.addWidget("com.cazonet.valcon.clock");
