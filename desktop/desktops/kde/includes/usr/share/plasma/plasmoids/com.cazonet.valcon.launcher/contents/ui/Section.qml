import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3

// One entry of the section list.
PC3.AbstractButton {
    id: section
    property bool current
    signal chosen()

    padding: Kirigami.Units.smallSpacing * 1.75
    leftPadding: Kirigami.Units.largeSpacing
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    onClicked: chosen()
    Keys.onReturnPressed: chosen()
    Accessible.role: Accessible.PageTab
    Accessible.selected: current

    contentItem: RowLayout {
        spacing: Kirigami.Units.largeSpacing
        Kirigami.Icon {
            implicitWidth: Kirigami.Units.iconSizes.small
            implicitHeight: implicitWidth
            source: section.icon.name
            isMask: true
            color: label.color
        }
        PC3.Label {
            id: label
            Layout.fillWidth: true
            text: section.text
            elide: Text.ElideRight
            color: section.current ? Kirigami.Theme.highlightColor : Kirigami.Theme.textColor
            font.weight: section.current ? Font.DemiBold : Font.Normal
        }
    }
    background: Rectangle {
        radius: Kirigami.Units.largeSpacing
        color: section.current ? Qt.alpha(Kirigami.Theme.highlightColor, 0.16)
             : Qt.alpha(Kirigami.Theme.textColor, section.hovered || section.visualFocus ? 0.07 : 0)
        Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }
    }
}
