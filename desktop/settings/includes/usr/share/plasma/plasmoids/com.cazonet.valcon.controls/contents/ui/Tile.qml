// One switch of the quick panel. A click turns it on or off; the arrow opens more.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3

Rectangle {
    id: tile

    required property string icon
    required property string title
    property string note: ""
    property bool on: false
    property bool arrow: false
    property bool warn: false
    signal toggled
    signal more

    // What is on but needs a look must not pass for something that works: it stays dark, with a coloured edge.
    readonly property bool lit: on && !warn
    readonly property color ink: lit ? Kirigami.Theme.highlightedTextColor : Kirigami.Theme.textColor

    Layout.fillWidth: true
    Layout.preferredWidth: 1
    implicitHeight: Kirigami.Units.gridUnit * 3
    activeFocusOnTab: true
    Accessible.role: Accessible.CheckBox
    Accessible.name: title
    Accessible.description: note
    Accessible.checked: on
    Accessible.onPressAction: toggled()
    Keys.onSpacePressed: toggled()
    Keys.onReturnPressed: toggled()
    Keys.onRightPressed: if (arrow) more()

    color: lit ? Kirigami.Theme.highlightColor : Qt.alpha(Kirigami.Theme.textColor, hover.hovered ? 0.12 : 0.07)
    border.width: activeFocus || warn ? 2 : 0
    border.color: warn ? Kirigami.Theme.neutralTextColor : Kirigami.Theme.textColor

    HoverHandler { id: hover }
    TapHandler { onTapped: tile.toggled() }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Kirigami.Units.largeSpacing
        spacing: Kirigami.Units.largeSpacing
        Kirigami.Icon {
            source: tile.icon
            isMask: true
            color: tile.warn ? Kirigami.Theme.neutralTextColor : tile.ink
            Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
            Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
        }
        ColumnLayout {
            spacing: 0
            PC3.Label {
                Layout.fillWidth: true
                text: tile.title
                textFormat: Text.PlainText
                color: tile.ink
                elide: Text.ElideRight
                font.weight: Font.DemiBold
            }
            PC3.Label {
                Layout.fillWidth: true
                visible: text !== ""
                text: tile.note
                textFormat: Text.PlainText
                color: tile.ink
                opacity: 0.8
                elide: Text.ElideRight
                wrapMode: Text.Wrap
                maximumLineCount: tile.warn ? 2 : 1
                font: Kirigami.Theme.smallFont
            }
        }
        Item {
            visible: tile.arrow
            Layout.fillHeight: true
            Layout.preferredWidth: Kirigami.Units.gridUnit * 1.8
            Rectangle { width: 1; height: parent.height - 16; y: 8; color: tile.ink; opacity: 0.25 }
            Kirigami.Icon {
                anchors.centerIn: parent
                width: Kirigami.Units.iconSizes.small
                height: width
                source: "go-next-symbolic"
                isMask: true
                color: tile.ink
            }
            TapHandler {
                gesturePolicy: TapHandler.WithinBounds
                onTapped: tile.more()
            }
        }
    }
}
