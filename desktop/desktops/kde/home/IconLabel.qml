import QtQuick
import org.kde.plasma.components as PlasmaComponents3
import org.kde.plasma.plasmoid

// The name below an icon on the desktop. It stays readable on any picture.
PlasmaComponents3.Label {
    elide: Text.ElideRight
    wrapMode: Text.Wrap
    textFormat: Text.PlainText
    color: "white"
    style: Plasmoid.isContainment ? Text.Outline : Text.Normal
    styleColor: Qt.rgba(0, 0, 0, 0.55)
}
