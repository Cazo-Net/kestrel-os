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
    readonly property bool named: height > 56
    readonly property color ink: active ? Kirigami.Theme.highlightedTextColor
                               : calling ? Kirigami.Theme.highlightColor
                               : Qt.alpha(Kirigami.Theme.textColor, containsMouse || activeFocus ? 1 : 0.75)

    signal chosen()
    signal another()         // the middle button
    signal menuAsked()

    implicitWidth: 84
    implicitHeight: 64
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
        }
    }
    Rectangle {
        anchors.fill: parent
        visible: !entry.active && (entry.containsMouse || entry.activeFocus)
        color: Qt.alpha(Kirigami.Theme.textColor, 0.07)
    }
    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        visible: entry.open && !entry.active
        width: 3
        height: 20
        color: entry.calling ? Kirigami.Theme.highlightColor : Qt.alpha(Kirigami.Theme.textColor, 0.35)
    }
    LineIcon {
        id: icon
        anchors.horizontalCenter: parent.horizontalCenter
        y: Math.round((parent.height - height - (entry.named ? 4 + label.height : 0)) / 2)
        color: entry.ink
    }
    Text {
        id: label
        visible: entry.named
        anchors { top: icon.bottom; topMargin: 4; left: parent.left; right: parent.right; margins: 3 }
        horizontalAlignment: Text.AlignHCenter
        text: entry.name
        textFormat: Text.PlainText
        elide: Text.ElideRight
        color: entry.ink
        renderType: Text.NativeRendering
        font {
            family: Kirigami.Theme.defaultFont.family
            pointSize: Kirigami.Theme.defaultFont.pointSize * 0.85
            weight: entry.active ? Font.DemiBold : Font.Normal
        }
    }
}
