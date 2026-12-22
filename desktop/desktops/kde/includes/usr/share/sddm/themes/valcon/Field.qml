import QtQuick
import QtQuick.Controls.Basic as Controls

Controls.TextField {
    id: field
    implicitHeight: 46
    leftPadding: 14
    rightPadding: 14
    color: config.text
    placeholderTextColor: config.muted
    selectionColor: config.accent
    selectedTextColor: "#14100A"
    passwordCharacter: "•"
    font { family: config.font; pixelSize: 15 }
    background: Rectangle {
        radius: 10
        color: Qt.alpha(config.text, 0.06)
        border.width: field.activeFocus ? 1.5 : 1
        border.color: field.activeFocus ? config.accent : Qt.alpha(config.text, 0.16)
        Behavior on border.color { ColorAnimation { duration: 120 } }
    }
}
