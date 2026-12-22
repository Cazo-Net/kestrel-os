import QtQuick
import org.kde.kirigami as Kirigami

// A line icon in the color of the text around it, or an application's own icon.
Kirigami.Icon {
    property string line
    property var picture

    implicitWidth: 24
    implicitHeight: 24
    source: line.length ? `file:///usr/share/valcon/lines/${line}.svg` : picture
    isMask: line.length > 0
    color: Kirigami.Theme.textColor
    roundToIconSize: false
    animated: false
}
