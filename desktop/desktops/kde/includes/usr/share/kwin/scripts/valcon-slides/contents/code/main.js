// Okular shows its slides on the screen that its window is on, and its own list of screens does not work on Wayland: the slides
// stay there, no longer full screen. So from the first screen, the one with the bar, they go to the projector. LibreOffice does that
// by itself. Whoever has the window on another screen already chose it.
workspace.windowAdded.connect(window => {
    const [first, other] = workspace.screenOrder;
    if (other && window.fullScreen && window.desktopFileName === "org.kde.okular" && window.output === first
        && workspace.windowList().some(each => each !== window && each.pid === window.pid && each.normalWindow))
        workspace.sendClientToScreen(window, other);
});
