// One switch of the quick panel. A click turns it on or off; the arrow opens more.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3
import com.cazonet.valcon as Valcon

Item {
    id: tile

    required property string icon
    required property string title
    property string note: ""
    property bool on: false
    property bool arrow: false
    property bool warn: false
    signal toggled
    signal more

    // What is on but needs a look must not pass for something that works: it stays dark, with an edge of its own.
    readonly property bool lit: on && !warn
    readonly property color ink: Kirigami.Theme.textColor

    Layout.fillWidth: true
    Layout.preferredWidth: 1
    implicitHeight: Math.max(Kirigami.Units.gridUnit * 3, said.implicitHeight + 12)     // with large letters
    activeFocusOnTab: true
    Accessible.role: Accessible.CheckBox
    Accessible.name: title
    Accessible.description: note
    Accessible.checked: on
    Accessible.onPressAction: toggled()
    Keys.onSpacePressed: toggled()
    Keys.onReturnPressed: toggled()
    // The arrow points the way the page turns: to the left in Arabic and Hebrew.
    readonly property bool turned: Qt.application.layoutDirection === Qt.RightToLeft
    Keys.onRightPressed: event => { event.accepted = arrow && !turned; if (event.accepted) more(); }
    Keys.onLeftPressed: event => { event.accepted = arrow && turned; if (event.accepted) more(); }

    Valcon.Card {
        anchors.fill: parent
        radius: 11
        warm: tile.lit ? hover.hovered ? 0.44 : 0.36 : 0
        edge: tile.warn ? Kirigami.Theme.neutralTextColor : tile.activeFocus ? Kirigami.Theme.textColor
              : tile.lit ? Kirigami.Theme.highlightColor : over(hover.hovered ? 0.3 : 0.17)
    }
    HoverHandler { id: hover }
    TapHandler { onTapped: tile.toggled() }

    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: Kirigami.Units.largeSpacing
        spacing: Kirigami.Units.largeSpacing
        Kirigami.Icon {
            source: tile.icon
            isMask: true
            color: tile.warn ? Kirigami.Theme.neutralTextColor : tile.lit ? Kirigami.Theme.highlightColor : tile.ink
            Layout.preferredWidth: Kirigami.Units.iconSizes.smallMedium
            Layout.preferredHeight: Kirigami.Units.iconSizes.smallMedium
        }
        ColumnLayout {
            id: said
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
                source: tile.turned ? "go-previous-symbolic" : "go-next-symbolic"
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
