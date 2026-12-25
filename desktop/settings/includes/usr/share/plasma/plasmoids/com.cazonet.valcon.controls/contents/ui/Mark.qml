// A few words in a thin frame: what kind of network this is, or where traffic goes.
import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3

Rectangle {
    id: mark

    property alias text: words.text
    property color ink: Kirigami.Theme.textColor

    implicitWidth: words.implicitWidth + 14
    implicitHeight: words.implicitHeight + 6
    radius: 7
    color: Qt.alpha(ink, 0.07)
    border.color: Qt.alpha(ink, 0.3)

    PC3.Label {
        id: words
        anchors.centerIn: parent
        textFormat: Text.PlainText
        color: mark.ink
        font: Kirigami.Theme.smallFont
    }
}
