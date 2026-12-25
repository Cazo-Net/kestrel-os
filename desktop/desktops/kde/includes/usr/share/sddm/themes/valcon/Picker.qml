import QtQuick
import QtQuick.Controls.Basic as Controls

// Small text button that opens a menu of choices.
Controls.AbstractButton {
    id: picker
    property alias model: choices.model
    property string textRole: "name"
    property int currentIndex: 0
    property string currentText

    signal picked(int index)

    visible: choices.count > 1
    hoverEnabled: true
    height: 44
    padding: 12
    focusPolicy: Qt.TabFocus
    onClicked: popup.open()
    Keys.onReturnPressed: click()

    contentItem: Row {
        spacing: 8
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: picker.currentText
            color: picker.hovered || picker.visualFocus ? config.text : config.muted
            font { family: config.font; pixelSize: 15 }
        }
        Line {
            anchors.verticalCenter: parent.verticalCenter
            size: 16
            path: "M6 15l6 -6l6 6"
        }
    }
    background: Rectangle {
        radius: 9
        color: Qt.alpha(config.text, picker.down ? 0.16 : picker.hovered ? 0.09 : 0)
        border.width: picker.visualFocus ? 2 : 0
        border.color: config.accent
    }

    Controls.Popup {
        id: popup
        x: picker.mirrored ? picker.width - width : 0
        y: -height - 6
        padding: 5
        width: 260
        focus: true
        onOpened: choices.forceActiveFocus()
        background: Rectangle {
            radius: 11
            color: config.sheet
            border.color: Qt.alpha(config.text, 0.17)
        }
        contentItem: ListView {
            id: choices
            implicitHeight: Math.min(contentHeight, 320)
            clip: true
            currentIndex: picker.currentIndex
            Keys.onReturnPressed: { picker.picked(currentIndex); popup.close(); }
            delegate: Controls.ItemDelegate {
                id: choice
                required property int index
                required property var model
                width: ListView.view.width
                highlighted: ListView.isCurrentItem
                text: picker.textRole.length ? (model[picker.textRole] ?? model.modelData?.[picker.textRole] ?? "") : ""
                contentItem: Text {
                    text: choice.text
                    elide: Text.ElideRight
                    color: choice.highlighted ? config.onAccent : config.text
                    font { family: config.font; pixelSize: 15 }
                }
                background: Rectangle {
                    radius: 8
                    color: choice.highlighted ? config.accent : Qt.alpha(config.text, choice.hovered ? 0.09 : 0)
                }
                onClicked: { picker.picked(index); popup.close(); }
            }
        }
    }
}
