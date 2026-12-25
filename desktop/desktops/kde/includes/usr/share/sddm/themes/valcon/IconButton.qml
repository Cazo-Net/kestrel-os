import QtQuick
import QtQuick.Controls.Basic as Controls

// A square button with a line icon.
Controls.AbstractButton {
    id: button
    property alias path: drawing.path
    property bool on

    implicitWidth: 44
    implicitHeight: 44
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.name: text
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()

    background: Rectangle {
        radius: 9
        color: Qt.alpha(config.text, button.down ? 0.16 : button.hovered ? 0.09 : 0)
        border.width: button.visualFocus ? 2 : 0
        border.color: config.accent
    }
    contentItem: Item {
        Line {
            id: drawing
            anchors.centerIn: parent
            ink: button.on ? config.accent : button.hovered || button.visualFocus ? config.text : config.muted
        }
    }
    Controls.ToolTip {
        visible: button.hovered && button.text && !button.on
        delay: 600
        padding: 8
        contentItem: Text {
            text: button.text
            color: config.text
            font { family: config.font; pixelSize: 14 }
        }
        background: Rectangle {
            radius: 11
            color: config.sheet
            border.color: Qt.alpha(config.text, 0.17)
        }
    }
}
