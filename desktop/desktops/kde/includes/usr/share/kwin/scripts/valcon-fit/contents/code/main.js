// GTK's window to open and save files, as in Firefox and LibreOffice, asks for 1070 pixels of height. Its lower end, where the
// kind of file is chosen, was below the screen. Only windows that belong to another one: a game may cover the panels.
function shrink(window) {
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

// The buttons of a dialog are at its end. That was off the screen when the options of a print dialog opened below it, or under
// the bar, which gives way only to windows that stand in it.
function free(window) {
    const now = window.frameGeometry, area = workspace.clientArea(KWin.PlacementArea, window), end = now.y + now.height;
    const covering = workspace.windowList().filter(bar => bar.dock && !bar.hidden && end > bar.y && now.y < bar.y
        && now.x < bar.x + bar.width && now.x + now.width > bar.x);
    if (!covering.length && end <= area.y + area.height)
        return;
    const room = Math.min(area.y + area.height, ...covering.map(bar => bar.y)) - area.y;
    if (now.height > room)
        window.keepAbove = true;
    if (now.height <= area.height)
        window.frameGeometry = {
            x: now.x,
            y: Math.round(area.y + Math.max(0, room - now.height) / 2),
            width: now.width,
            height: now.height,
        };
}

workspace.windowAdded.connect(window => {
    if (!window.transient || window.popupWindow || window.fullScreen || !window.resizeable)
        return;
    shrink(window);
    free(window);
    window.frameGeometryChanged.connect(before => {
        if (window.frameGeometry.height > before.height && !window.move && !window.resize && !window.fullScreen && !window.maximizeMode)
            free(window);
    });
});
