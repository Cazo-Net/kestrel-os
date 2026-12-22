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
    padding: 10
    focusPolicy: Qt.TabFocus
    onClicked: popup.open()
    Keys.onReturnPressed: click()

    contentItem: Text {
        text: picker.currentText + "  ⌄"
        color: picker.hovered || picker.visualFocus ? config.text : config.muted
        font { family: config.font; pixelSize: 14 }
    }
    background: Rectangle {
        radius: 8
        color: Qt.alpha(config.text, picker.hovered ? 0.10 : 0)
        border.width: picker.visualFocus ? 2 : 0
        border.color: config.accent
    }

    Controls.Popup {
        id: popup
        y: -height - 6
        padding: 6
        width: 240
        focus: true
        onOpened: choices.forceActiveFocus()
        background: Rectangle {
            radius: 12
            color: config.panel
            border.color: Qt.alpha(config.text, 0.16)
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
                    color: choice.highlighted ? config.accent : config.text
                    font { family: config.font; pixelSize: 14 }
                }
                background: Rectangle {
                    radius: 8
                    color: Qt.alpha(config.text, choice.hovered ? 0.10 : 0)
                }
                onClicked: { picker.picked(index); popup.close(); }
            }
        }
    }
}
