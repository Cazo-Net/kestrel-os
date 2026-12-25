// How strong a wireless network is: four bars, as many filled as it has strength.
import QtQuick
import org.kde.kirigami as Kirigami

Item {
    id: bars

    property int strength: 0            // 0 to 100
    property color ink: Kirigami.Theme.textColor

    implicitWidth: 18
    implicitHeight: 16

    Repeater {
        model: 4
        Rectangle {
            required property int index
            x: index * 5
            width: 3
            height: 4 + index * 4
            y: bars.height - height
            radius: 1
            color: bars.ink
            opacity: bars.strength > index * 25 + 5 ? 1 : 0.25
        }
    }
}
