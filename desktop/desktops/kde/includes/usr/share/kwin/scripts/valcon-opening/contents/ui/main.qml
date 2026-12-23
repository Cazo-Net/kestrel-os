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
    x: Workspace.cursorPos.x + 14
    y: Workspace.cursorPos.y + 6
    visible: false
    color: "transparent"
    flags: Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput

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
            hopper.visible = patience.running;
        }
    }
    Timer {
        id: patience
        interval: 20000
        onTriggered: hopper.visible = false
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
