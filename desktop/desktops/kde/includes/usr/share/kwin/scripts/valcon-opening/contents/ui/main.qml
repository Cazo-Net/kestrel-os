import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.kwin
import com.cazonet.valcon.system as System

// The icon of an application hops beside the pointer while the application opens. KWin's own effect
// for that needs 3D, so this one takes its place without. The dock says what is opening.
Window {
    id: hopper

    width: 32
    height: 44
    // Below the pointer, or above it at the lower edge, where the dock is.
    readonly property rect area: Workspace.virtualScreenGeometry
    property bool follows   // else every move of the pointer would place a window that nobody sees
    readonly property point pointer: follows ? Workspace.cursorPos : Qt.point(0, 0)
    x: Math.min(pointer.x + 14, area.x + area.width - width)
    y: pointer.y + (pointer.y + 6 + height > area.y + area.height ? -height - 2 : 6)
    visible: false
    color: "transparent"
    flags: Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput

    function show(yes) {
        if (yes) {
            follows = true;     // first, so that it appears in the right place
        }
        visible = yes;
        follows = yes;
    }

    Component.onCompleted: {
        if (System.Shell.plain) {
            System.Shell.hearOpening();
        }
    }
    Connections {
        target: System.Shell
        function onOpeningChanged() {
            if (System.Shell.opening) {
                icon.source = System.Shell.opening;
                patience.restart();
            } else {
                patience.stop();
            }
            hopper.show(patience.running);
        }
    }
    Timer {
        id: patience
        interval: 20000
        onTriggered: hopper.show(false)
    }
    Kirigami.Icon {
        id: icon
        width: 32
        height: 32
        y: 12
        SequentialAnimation on y {
            running: hopper.visible
            loops: Animation.Infinite
            NumberAnimation { to: 0; duration: 260; easing.type: Easing.OutQuad }
            NumberAnimation { to: 12; duration: 260; easing.type: Easing.InQuad }
        }
    }
}
