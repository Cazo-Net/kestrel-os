import QtQuick
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.plasmoid

// The name below an icon on the desktop. It stays readable on any picture: a thin dark edge alone
// is not enough on a bright one, so a veil lies behind the words. On a dark picture it can hardly be seen.
PlasmaComponents3.Label {
    id: name

    elide: Text.ElideRight
    wrapMode: Text.Wrap
    textFormat: Text.PlainText
    color: "white"
    style: Plasmoid.isContainment ? Text.Outline : Text.Normal
    styleColor: Qt.rgba(0, 0, 0, 0.7)
    // Plasma puts invisible signs into the names of files, and those of another font would push the lines apart.
    lineHeightMode: Text.FixedHeight
    lineHeight: measure.height
    FontMetrics { id: measure; font: name.font }
    Rectangle {
        z: -1
        visible: Plasmoid.isContainment
        anchors.centerIn: parent
        width: Math.min(name.contentWidth, name.width) + 10
        height: name.contentHeight + 2
        radius: 6
        color: Qt.rgba(0, 0, 0, 0.4)
    }
}
