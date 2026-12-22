import QtQuick
import org.kde.kwin

// Plasma hides the bar when the pointer leaves it. A quick pointer can touch the screen edge
// and be gone before the bar learns that the pointer was there, and then the bar would stay.
// KWin looks for what is under the pointer when that moves or when the windows change, so a
// window of one pixel, outside the screen, makes it look as soon as the bar shows.
Item {
    id: root

    function watch(window) {
        if (window.dock) {
            window.hiddenChanged.connect(() => {
                if (!window.hidden) {
                    pixel.show();
                    pixel.hide();
                }
            });
        }
    }

    Component.onCompleted: Workspace.windows.forEach(watch)

    Connections {
        target: Workspace
        function onWindowAdded(window) {
            root.watch(window);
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
}
