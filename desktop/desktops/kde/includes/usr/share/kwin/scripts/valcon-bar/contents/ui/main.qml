import QtQuick
import org.kde.kwin
import com.cazonet.valcon.system as System

// The bar has three pieces, and where it hides KWin lets only the piece at the pointer come out of the
// edge. So this tells Plasma that the pointer has touched the edge, there or between the pieces. Then all
// of them come, and go again when nobody uses them, see Room in system/system.cpp.
//
// A quick pointer can be gone before the bar shows, so that Plasma never sees it on the bar. KWin looks
// for what is under the pointer when that moves or when the windows change, so a window of one pixel,
// outside the screen, makes it look as soon as the bar shows.
Item {
    id: root

    property var bars: new Set()
    property var hiding: []      // the edges where a bar hides now

    function watch(window) {
        if (window.dock) {
            loading.call();
            bars.add(window);
            window.hiddenChanged.connect(() => {
                look();
                if (!window.hidden) {
                    pixel.show();
                    pixel.hide();
                    if (window.output) System.Shell.tellTouch(window.output.name);
                }
            });
            look();
        }
    }

    // A piece in a corner stands at two edges, and the bar at the one that all pieces have in common.
    function look() {
        const found = new Set();
        for (const output of Workspace.screens) {
            const pieces = Array.from(bars).filter(bar => bar.output === output);
            if (pieces.some(bar => bar.hidden)) {
                const screen = output.geometry;
                const at = {
                    [ScreenEdgeHandler.BottomEdge]: bar => bar.y + bar.height >= screen.y + screen.height,
                    [ScreenEdgeHandler.LeftEdge]: bar => bar.x <= screen.x,
                    [ScreenEdgeHandler.RightEdge]: bar => bar.x + bar.width >= screen.x + screen.width,
                    [ScreenEdgeHandler.TopEdge]: bar => bar.y <= screen.y,
                };
                const edge = Object.keys(at).find(edge => pieces.every(bar => at[edge](bar.frameGeometry)));
                if (edge) found.add(Number(edge));
            }
        }
        hiding = Array.from(found);
    }

    Component.onCompleted: Workspace.windows.forEach(watch)

    Connections {
        target: Workspace
        function onWindowAdded(window) {
            root.watch(window);
        }
        function onWindowRemoved(window) {
            if (root.bars.delete(window)) {
                root.look();
            }
        }
    }

    Instantiator {
        model: root.hiding
        delegate: ScreenEdgeHandler {
            required property int modelData
            edge: modelData
            onActivated: System.Shell.tellTouch(Workspace.screenAt(Workspace.cursorPos).name)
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

    // The loading screen after login stays until all bars are there, see startup/loading.c.
    // Nobody has this name later.
    DBusCall {
        id: loading
        service: "com.cazonet.valcon.Loading"
        path: "/KSplash"
        dbusInterface: "org.kde.KSplash"
        method: "setStage"
        arguments: ["bar"]
    }
}
