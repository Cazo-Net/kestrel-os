import QtQuick
import org.kde.kwin

// Plasma hides the bar when the pointer leaves it. A quick pointer can touch the screen edge and
// be gone before the bar shows, so that Plasma never sees it on the bar, and the bar would stay.
//
// - KWin looks for what is under the pointer when that moves or when the windows change, so a
//   window of one pixel, outside the screen, makes it look as soon as the bar shows.
// - A moment later, a bar that is still there without the pointer makes Plasma decide again.
//   A bar that is in use, for example with its menu open, stays then.
Item {
    id: root

    property var shown: new Set()   // the bars that have just appeared

    function watch(window) {
        if (window.dock) {
            loading.call();
            window.hiddenChanged.connect(() => {
                if (window.hidden) {
                    shown.delete(window);
                } else {
                    pixel.show();
                    pixel.hide();
                    shown.add(window);
                    moment.restart();
                }
            });
        }
    }

    function hasPointer(window) {
        const at = Workspace.cursorPos;
        const area = window.frameGeometry;
        return at.x >= area.x && at.x < area.x + area.width && at.y >= area.y && at.y < area.y + area.height;
    }

    Component.onCompleted: Workspace.windows.forEach(watch)

    Connections {
        target: Workspace
        function onWindowAdded(window) {
            root.watch(window);
        }
        function onWindowRemoved(window) {
            root.shown.delete(window);
        }
    }

    Window {
        id: pixel
        x: -9
        y: -9
        width: 1
        height: 1
        color: "transparent"
        flags: Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput
    }

    Timer {
        id: moment
        interval: 1200   // longer than Plasma takes to hide a bar that the pointer has left
        onTriggered: {
            if (!Array.from(root.shown).every(root.hasPointer)) {
                plasma.call();
            }
            root.shown.clear();
        }
    }

    // The loading screen after login stays until the first bar is there, see startup/loading.c.
    // Nobody has this name later.
    DBusCall {
        id: loading
        service: "com.cazonet.valcon.Loading"
        path: "/KSplash"
        dbusInterface: "org.kde.KSplash"
        method: "setStage"
        arguments: ["bar"]
    }

    // Plasma decides again whether a bar hides when its way of hiding changes.
    DBusCall {
        id: plasma
        service: "org.kde.plasmashell"
        path: "/PlasmaShell"
        dbusInterface: "org.kde.PlasmaShell"
        method: "evaluateScript"
        arguments: [`for (const bar of panels()) {
            const hiding = bar.hiding;
            if (hiding == "autohide" || hiding == "dodgewindows") {
                bar.hiding = "windowsgobelow";
                bar.hiding = hiding;
            }
        }`]
    }
}
