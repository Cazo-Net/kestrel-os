import QtQuick
import org.kde.kirigami as Kirigami

// One entry of the bar: an icon above a short name. The active one is amber with a cut corner.
MouseArea {
    id: entry

    property string name
    property alias line: icon.line
    property alias picture: icon.picture
    property bool active
    property bool open       // has a window
    property bool calling    // a window wants attention
    property int edge: Qt.LeftEdge     // the edge of the screen where the bar is
    readonly property bool upright: edge === Qt.LeftEdge || edge === Qt.RightEdge
    readonly property bool named: height > 48
    readonly property color ink: active ? Kirigami.Theme.highlightedTextColor
                               : calling ? Kirigami.Theme.highlightColor
                               : Qt.alpha(Kirigami.Theme.textColor, containsMouse || activeFocus ? 1 : 0.75)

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
        anchors.fill: parent
        active: entry.active
        sourceComponent: Cut {
            color: Kirigami.Theme.highlightColor
            mirrored: entry.edge === Qt.RightEdge
        }
    }
    Rectangle {
        anchors.fill: parent
        visible: !entry.active && (entry.containsMouse || entry.activeFocus)
        color: Qt.alpha(Kirigami.Theme.textColor, 0.07)
    }
    Rectangle {
        visible: entry.open && !entry.active
        x: entry.edge === Qt.RightEdge ? parent.width - width : entry.upright ? 0 : Math.round((parent.width - width) / 2)
        y: entry.edge === Qt.BottomEdge ? parent.height - height : entry.upright ? Math.round((parent.height - height) / 2) : 0
        width: entry.upright ? 3 : 20
        height: entry.upright ? 20 : 3
        color: entry.calling ? Kirigami.Theme.highlightColor : Qt.alpha(Kirigami.Theme.textColor, 0.35)
    }
    LineIcon {
        id: icon
        width: 20
        height: 20
        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.round((parent.height - height - (entry.named ? 3 + label.height : 0)) / 2)
        color: entry.ink
    }
    Text {
        id: label
        visible: entry.named
        anchors { top: icon.bottom; topMargin: 3; left: parent.left; right: parent.right; margins: 1 }
        horizontalAlignment: Text.AlignHCenter
        text: entry.name
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: entry.ink
        renderType: Text.NativeRendering
        font {
            family: Kirigami.Theme.defaultFont.family
            pointSize: Kirigami.Theme.defaultFont.pointSize * 0.78
            weight: entry.active ? Font.DemiBold : Font.Normal
        }
    }
}
