// The bar with the start button, as it is on a new desktop: floating at the bottom, with the icons of
// the applications in color. "valcon-desktop bar" gives it another place or shape, with the same parts.
// It always shows, so that the falcon, the start button, is easy to find. Settings and Customize can
// hide it until the mouse reaches the edge. Every theme starts with it, and "Add Panel" brings it back.
const known = knownWidgetTypes;
const bar = new Panel;
bar.location = "bottom";
bar.height = 64;
bar.alignment = "center";
bar.lengthMode = "fit";
bar.floating = true;
bar.opacity = "opaque";
bar.hiding = "none";

bar.addWidget("com.cazonet.valcon.launcher");
const tasks = bar.addWidget("com.cazonet.valcon.tasks");
tasks.currentConfigGroup = ["General"];
tasks.writeConfig("launchers", [
    "io.calamares.calamares",  // the installer, only in the live system
    "firefox-esr", "org.kde.konsole", "valcon-files", "valcon-recon", "valcon-ai", "valcon-gaming", "valcon-settings",
].filter(name => applicationExists(name)).map(name => `applications:${name}.desktop`));
bar.addWidget("com.cazonet.valcon.desks");   // hidden, only longer bars show the desks
const space = bar.addWidget("org.kde.plasma.panelspacer");
space.currentConfigGroup = ["General"];
space.writeConfig("expanding", false);
space.writeConfig("length", 8);
if (known.includes("com.cazonet.valcon.privacy")) {
    bar.addWidget("com.cazonet.valcon.privacy");
}
const tray = bar.addWidget("org.kde.plasma.systemtray");
// The tray keeps its settings in a containment of its own.
const trayItems = desktopById(tray.readConfig("SystrayContainmentId"));
if (trayItems) {
    trayItems.currentConfigGroup = ["General"];
    trayItems.writeConfig("shownItems", ["org.kde.plasma.notifications"]);
    // The quick panel shows these, so the tray does not show them again.
    trayItems.writeConfig("hiddenItems", [
        "org.kde.plasma.networkmanagement", "org.kde.plasma.bluetooth", "org.kde.plasma.volume",
        "org.kde.plasma.brightness", "org.kde.plasma.battery",
    ]);
}
bar.addWidget("com.cazonet.valcon.controls").globalShortcut = "Meta+X";
bar.addWidget("com.cazonet.valcon.clock");
