import QtQuick
import QtQuick.Controls.Basic as Controls

// A text field in the strip. Its drawing is amber while it has the focus.
Controls.TextField {
    id: field
    property string path

    leftPadding: path.length ? 52 : 20
    rightPadding: 14
    verticalAlignment: TextInput.AlignVCenter
    color: config.text
    placeholderTextColor: config.muted
    selectionColor: config.accent
    selectedTextColor: config.onAccent
    passwordCharacter: "•"
    font { family: config.font; pixelSize: 17 }
    background: Item {
        Line {
            x: 18
            anchors.verticalCenter: parent.verticalCenter
            path: field.path
            ink: field.activeFocus ? config.accent : config.muted
        }
    }
}
