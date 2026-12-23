/*
    The message that appears when a key changes the volume, the brightness and so on.
    The properties are those of Plasma's OsdItem.qml, by Martin Klapetek and Kai Uwe Broulik.

    SPDX-License-Identifier: GPL-3.0-only
*/
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami

RowLayout {
    id: root

    // Set by Plasma.
    property int timeout: 1800
    property var osdValue
    property int osdMaxValue: 100
    property string osdAdditionalText
    property string icon
    property bool showingProgress

    readonly property int percent: Math.round(Number(osdValue) || 0)
    // Louder than the hardware was made for.
    readonly property color level: percent > 125 ? Kirigami.Theme.negativeTextColor : percent > 100 ? Kirigami.Theme.neutralTextColor : Kirigami.Theme.highlightColor

    width: Layout.preferredWidth
    height: Layout.preferredHeight
    Layout.preferredWidth: showingProgress ? 300 : Math.min(Math.max(implicitWidth, 160), Screen.desktopAvailableWidth / 2)
    Layout.preferredHeight: Math.max(44, implicitHeight)
    Layout.minimumWidth: Layout.preferredWidth
    Layout.maximumWidth: Layout.preferredWidth
    Layout.minimumHeight: Layout.preferredHeight
    Layout.maximumHeight: Layout.preferredHeight
    spacing: 14

    Kirigami.Icon {
        id: sign
        Layout.leftMargin: 12
        Layout.preferredWidth: 26
        Layout.preferredHeight: 26
        source: root.icon
        visible: valid
    }
    ColumnLayout {
        Layout.fillWidth: true
        spacing: 7
        Text {
            Layout.fillWidth: true
            Layout.leftMargin: sign.visible ? 0 : 12
            Layout.rightMargin: root.showingProgress ? 0 : 14
            visible: text !== ""
            text: (root.showingProgress ? root.osdAdditionalText : root.osdValue) ?? ""
            textFormat: Text.PlainText
            elide: Text.ElideRight
            color: Kirigami.Theme.textColor
            font { family: Kirigami.Theme.defaultFont.family; pixelSize: root.showingProgress ? 12 : 15; weight: Font.Medium }
        }
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: 6
            visible: root.showingProgress
            radius: 3
            color: Qt.alpha(Kirigami.Theme.textColor, 0.16)
            Rectangle {
                width: parent.width * Math.min(1, root.percent / Math.max(1, root.osdMaxValue))
                height: parent.height
                radius: 3
                color: root.level
                Behavior on width { NumberAnimation { duration: 90; easing.type: Easing.OutCubic } }
            }
        }
    }
    Text {
        Layout.rightMargin: 14
        Layout.preferredWidth: 44
        visible: root.showingProgress
        horizontalAlignment: Text.AlignRight
        text: i18ndc("plasma_shell_org.kde.plasma.desktop", "Percentage value", "%1%", root.percent)
        textFormat: Text.PlainText
        color: root.percent > 100 ? root.level : Kirigami.Theme.textColor
        font { family: Kirigami.Theme.defaultFont.family; pixelSize: 15; weight: Font.DemiBold }
    }
}
