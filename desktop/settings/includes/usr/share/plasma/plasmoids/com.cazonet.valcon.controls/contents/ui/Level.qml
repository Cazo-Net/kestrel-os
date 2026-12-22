// A slider with an icon that mutes, for volume, microphone and brightness.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3

RowLayout {
    id: level

    required property string icon
    required property string title
    property int value: 0
    property int from: 0
    property bool canMute: false
    signal moved(int value)
    signal muted

    spacing: Kirigami.Units.largeSpacing

    PC3.ToolButton {
        icon.name: level.icon
        enabled: level.canMute
        opacity: 1
        display: PC3.AbstractButton.IconOnly
        text: `Mute: ${level.title}`
        onClicked: level.muted()
    }
    PC3.Slider {
        id: slider
        Layout.fillWidth: true
        from: level.from
        to: 100
        stepSize: 1
        Accessible.name: level.title
        onMoved: level.moved(value)
        Binding on value {   // follow the system, except while the user drags
            when: !slider.pressed
            value: level.value
        }
    }
    PC3.Label {
        Layout.preferredWidth: Kirigami.Units.gridUnit * 2.4
        horizontalAlignment: Text.AlignRight
        text: `${Math.round(slider.value)} %`
    }
}
