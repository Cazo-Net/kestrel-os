import QtQuick
import org.kde.kirigami as Kirigami
import com.cazonet.valcon.system as System

// A line icon in the color of the text around it, or an application's own icon.
Item {
    id: icon
    property string line
    property var picture
    property bool mask      // draw the picture in one color too
    property color color: Kirigami.Theme.textColor

    implicitWidth: 24
    implicitHeight: 24

    System.Line {
        anchors.fill: parent
        name: icon.line
        color: icon.color
    }
    Loader {
        anchors.fill: parent
        active: !icon.line && !!icon.picture
        sourceComponent: Kirigami.Icon {
            // Without a picture it is what the title bar shows then.
            source: System.Shell.hasPicture(icon.picture) ? icon.picture : "wayland"
            isMask: icon.mask
            color: icon.color
            roundToIconSize: false
            animated: false
        }
    }
}
