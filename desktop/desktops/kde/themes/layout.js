// Slim bar along the top: menu, clock in the centre, status and power on the right.
const top = new Panel;
top.location = "top";
top.height = 2 * Math.round(gridUnit * 1.7 / 2);
top.floating = false;

const menu = top.addWidget("org.kde.plasma.kickoff");
menu.currentConfigGroup = ["General"];
menu.writeConfig("icon", "valcon");
menu.writeConfig("menuLabel", "Valcon OS");
top.addWidget("org.kde.plasma.panelspacer");
const clock = top.addWidget("com.cazonet.valcon.clock");
clock.currentConfigGroup = ["Appearance"];
clock.writeConfig("dateDisplayFormat", "BesideTime");
clock.writeConfig("dateFormat", "custom");
clock.writeConfig("customDateFormat", "ddd, MMM d");
clock.writeConfig("autoFontAndSize", false);
clock.writeConfig("fontFamily", "Inter");
clock.writeConfig("fontSize", 10);
clock.writeConfig("fontWeight", 500);
top.addWidget("org.kde.plasma.panelspacer");
top.addWidget("org.kde.plasma.systemtray");
const power = top.addWidget("org.kde.plasma.lock_logout");
power.currentConfigGroup = ["General"];
power.writeConfig("show_lockScreen", false);
power.writeConfig("show_requestLogoutScreen", false);
power.writeConfig("show_requestShutDown", true);

// Floating dock at the bottom.
const dock = new Panel;
dock.location = "bottom";
dock.height = 2 * Math.round(gridUnit * 3.9 / 2);
dock.alignment = "center";
dock.lengthMode = "fit";
dock.floating = true;
dock.hiding = "dodgewindows";
const launchers = [
    "firefox-esr", "org.kde.konsole", "org.kde.dolphin", "valcon-customize", "valcon-ai", "systemsettings",
].filter(name => name != "valcon-ai" || applicationExists(name));
const tasks = dock.addWidget("org.kde.plasma.icontasks");
tasks.currentConfigGroup = ["General"];
tasks.writeConfig("launchers", launchers.map(name => "applications:" + name + ".desktop"));

for (const desktop of desktops()) {
    desktop.wallpaperPlugin = "org.kde.image";
    desktop.currentConfigGroup = ["Wallpaper", "org.kde.image", "General"];
    desktop.writeConfig("Image", "file:///usr/share/wallpapers/@WALLPAPER@/");
}
