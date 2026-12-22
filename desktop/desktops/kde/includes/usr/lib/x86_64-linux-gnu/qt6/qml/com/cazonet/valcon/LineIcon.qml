import QtQuick
import org.kde.kirigami as Kirigami
import com.cazonet.valcon.system as System

// A line icon in the color of the text around it, or an application's own icon.
Item {
    id: icon
    property string line
    property var picture
    property bool mask      // draw the picture in one color too
    property alias color: drawing.color

    implicitWidth: 24
    implicitHeight: 24

    System.Line {
        id: drawing
        anchors.fill: parent
        name: icon.line
        color: Kirigami.Theme.textColor
    }
    Loader {
        anchors.fill: parent
        active: !icon.line && !!icon.picture
        sourceComponent: Kirigami.Icon {
            source: icon.picture
            isMask: icon.mask
            color: icon.color
            roundToIconSize: false
            animated: false
        }
    }
}
