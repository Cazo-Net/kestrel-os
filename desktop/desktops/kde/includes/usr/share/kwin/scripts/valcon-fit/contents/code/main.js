// GTK's window to open and save files, as in Firefox and LibreOffice, asks for 1070 pixels of height. Its lower end, where the
// kind of file is chosen, was below the screen. Only windows that belong to another one: a game may cover the panels.
workspace.windowAdded.connect(window => {
    if (!window.transient || window.popupWindow || window.fullScreen || !window.resizeable)
        return;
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
});
