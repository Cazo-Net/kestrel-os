// The bar at the left edge: the falcon, applications with their names, desks, status and clock.
// It hides until the mouse reaches the edge.
const known = knownWidgetTypes;
const bar = new Panel;
bar.location = "left";
bar.height = 84;
bar.lengthMode = "fill";
bar.floating = false;
bar.opacity = "opaque";
bar.hiding = "autohide";

bar.addWidget("com.cazonet.valcon.launcher");
const tasks = bar.addWidget("com.cazonet.valcon.tasks");
tasks.currentConfigGroup = ["General"];
tasks.writeConfig("launchers", [
    "io.calamares.calamares",  // the installer, only in the live system
    "org.kde.konsole", "valcon-recon", "firefox-esr", "org.kde.dolphin", "valcon-ai", "valcon-vault",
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
    trayItems.writeConfig("shownItems", [
        "org.kde.plasma.notifications", "org.kde.plasma.networkmanagement", "org.kde.plasma.volume", "org.kde.plasma.battery",
    ]);
}
bar.addWidget("com.cazonet.valcon.clock");

for (const desktop of desktops()) {
    desktop.wallpaperPlugin = "org.kde.image";
    desktop.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    desktop.writeConfig("Image", "file:///usr/share/wallpapers/@WALLPAPER@/");
}
