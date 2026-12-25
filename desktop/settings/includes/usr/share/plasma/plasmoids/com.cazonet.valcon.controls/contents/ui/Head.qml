// The first line of a page of the quick panel: the way back, its name, and room for one switch.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3

RowLayout {
    id: head

    required property string title
    default property alias more: more.data
    signal back

    spacing: Kirigami.Units.smallSpacing

    PC3.ToolButton {
        icon.name: Qt.application.layoutDirection === Qt.RightToLeft ? "go-next-symbolic" : "go-previous-symbolic"
        text: "Back"
        display: PC3.AbstractButton.IconOnly
        onClicked: head.back()
    }
    Kirigami.Heading { level: 3; text: head.title; font.weight: Font.DemiBold; Layout.fillWidth: true }
    RowLayout { id: more }
}
