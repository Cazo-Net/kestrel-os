// GTK's window to open and save files, as in Firefox and LibreOffice, asks for 1070 pixels of height. Its lower end, where the
// kind of file is chosen, was below the screen. Only windows that belong to another one: a game may cover the panels.
function fit(window) {
    const area = workspace.clientArea(KWin.PlacementArea, window);
    const now = window.frameGeometry;
    if (now.width <= area.width && now.height <= area.height)
        return;
    const width = Math.min(now.width, area.width - 48), height = Math.min(now.height, area.height - 48);
    window.frameGeometry = {
        x: Math.round(area.x + (area.width - width) / 2),
        y: Math.round(area.y + (area.height - height) / 2),
        width: width,
        height: height,
    };
}

// The options of a print dialog open below it, and its buttons went off the screen or under the bar, which gives way only to
// windows that stand in it.
function follow(window, before) {
    const now = window.frameGeometry;
    if (now.height <= before.height || window.move || window.resize || window.fullScreen || window.maximizeMode)
        return;
    const area = workspace.clientArea(KWin.PlacementArea, window), end = now.y + now.height;
    const covered = workspace.windowList().some(bar => bar.dock && !bar.hidden && end > bar.y && now.y < bar.y
        && now.x < bar.x + bar.width && now.x + now.width > bar.x);
    if (now.height > area.height || !covered && end <= area.y + area.height)
        return;
    window.frameGeometry = {x: now.x, y: Math.round(area.y + (area.height - now.height) / 2), width: now.width, height: now.height};
}

workspace.windowAdded.connect(window => {
    if (!window.transient || window.popupWindow || window.fullScreen || !window.resizeable)
        return;
    fit(window);
    window.frameGeometryChanged.connect(before => follow(window, before));
});
