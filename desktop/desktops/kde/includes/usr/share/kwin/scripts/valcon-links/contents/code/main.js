// A link that LibreOffice and other programs open through xdg-open comes without the right to change the window in front.
// KWin then only marks the browser in the bar, and the link seems to do nothing. A browser asks for the front only when it
// was given a page, or when one of its notifications is clicked. Pages can't ask for it.
const browser = /firefox|librewolf|waterfox|zen_browser|^zen$|chromium|^(google-chrome|com\.google\.chrome)|brave|vivaldi|microsoft[.-]edge|opera|epiphany|falkon/i;

function watch(window) {
    if (!window.normalWindow)
        return;
    window.demandsAttentionChanged.connect(() => {
        if (window.demandsAttention && browser.test(window.desktopFileName))
            workspace.activeWindow = window;
    });
}

workspace.windowList().forEach(watch);
workspace.windowAdded.connect(watch);
