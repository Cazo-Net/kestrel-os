import QtQuick
import QtQuick.Controls.Basic as Controls

// Round button with a line icon, given as an SVG path on a 24 by 24 grid.
Controls.AbstractButton {
    id: button
    property string path
    property color ink: config.text
    property color fill: Qt.alpha(ink, 0.08)
    property real size: 44

    implicitWidth: size
    implicitHeight: size
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    Accessible.name: text
    Keys.onReturnPressed: click()
    Keys.onEnterPressed: click()

    background: Rectangle {
        radius: height / 2
        color: button.down ? Qt.darker(button.fill, 1.3) : button.hovered ? Qt.lighter(button.fill, 1.25) : button.fill
        border.width: button.visualFocus ? 2 : 1
        border.color: button.visualFocus ? config.accent : Qt.alpha(button.ink, 0.12)
        Behavior on color { ColorAnimation { duration: 120 } }
    }
    contentItem: Item {
        Image {
            anchors.centerIn: parent
            width: button.size * 0.46
            height: width
            sourceSize: Qt.size(width * Screen.devicePixelRatio, height * Screen.devicePixelRatio)
            source: "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24'><path d='"
                    + button.path + "' fill='none' stroke='" + String(button.ink).replace("#", "%23")
                    + "' stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round'/></svg>"
        }
    }
    Controls.ToolTip.visible: hovered && text
    Controls.ToolTip.delay: 600
    Controls.ToolTip.text: text
}
