import QtQuick
import org.kde.kirigami as Kirigami

// One entry of the dock: an icon. The active one stands on a lit card, and a mark shows an open window.
MouseArea {
    id: entry

    property string name
    property alias picture: icon.picture
    property bool active
    property bool open       // has a window
    property bool calling    // a window wants attention
    property int edge: Qt.LeftEdge     // the edge of the screen where the bar is
    readonly property bool upright: edge === Qt.LeftEdge || edge === Qt.RightEdge

    signal chosen()
    signal another()         // the middle button
    signal menuAsked()

    implicitWidth: 68
    implicitHeight: 54
    hoverEnabled: true
    activeFocusOnTab: true
    acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
    onPressed: mouse => {
        if (mouse.button === Qt.RightButton) {
            menuAsked();
        }
    }
    onClicked: mouse => {
        if (mouse.button === Qt.LeftButton) {
            chosen();
        } else if (mouse.button === Qt.MiddleButton) {
            another();
        }
    }
    Accessible.role: Accessible.Button
    Accessible.name: name
    Keys.onPressed: event => {
        if (event.key === Qt.Key_Return || event.key === Qt.Key_Enter || event.key === Qt.Key_Space) {
            entry.chosen();
        }
    }

    Loader {
        anchors { fill: parent; margins: 2 }
        active: entry.active
        sourceComponent: Card { radius: 13; cut: 0; warm: 0.32 }
    }
    Rectangle {
        anchors { fill: parent; margins: 2 }
        radius: 13
        visible: !entry.active && (entry.containsMouse || entry.activeFocus)
        color: Qt.alpha(Kirigami.Theme.textColor, 0.07)
    }
    Rectangle {
        visible: entry.open || entry.active
        radius: 1.5
        x: entry.edge === Qt.RightEdge ? parent.width - width : entry.upright ? 0 : Math.round((parent.width - width) / 2)
        y: entry.edge === Qt.BottomEdge ? parent.height - height : entry.upright ? Math.round((parent.height - height) / 2) : 0
        width: entry.upright ? 3 : 20
        height: entry.upright ? 20 : 3
        color: entry.active || entry.calling ? Kirigami.Theme.highlightColor : Qt.alpha(Kirigami.Theme.textColor, 0.35)
    }
    LineIcon {
        id: icon
        width: Math.round(Math.min(entry.width, entry.height) * 0.74 / 2) * 2
        height: width
        anchors.centerIn: parent
    }
}
