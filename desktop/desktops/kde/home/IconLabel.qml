import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.plasmoid

// The name below an icon on the desktop. On a plate in the theme's color it stays readable on any picture.
PlasmaComponents3.Label {
    id: name

    readonly property color ink: plate.Kirigami.Theme.textColor

    elide: Text.ElideRight
    wrapMode: Text.Wrap
    textFormat: Text.PlainText
    lineHeightMode: Text.FixedHeight
    lineHeight: Math.round(Kirigami.Units.gridUnit * 1.15)
    leftPadding: 2
    rightPadding: 2
    background: Item {
        Rectangle {
            id: plate
            Kirigami.Theme.inherit: false
            Kirigami.Theme.colorSet: Kirigami.Theme.Window
            anchors.centerIn: parent
            visible: Plasmoid.isContainment && name.text.length > 0
            width: Math.min(name.width, name.contentWidth + 10)
            height: name.contentHeight + 2
            radius: 7
            color: Qt.alpha(Kirigami.Theme.backgroundColor, 0.72)
        }
    }
}
