import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3

// One search result.
PC3.AbstractButton {
    id: result
    required property int index
    required property var model
    readonly property bool current: ListView.isCurrentItem

    text: model.display ?? ""
    padding: Kirigami.Units.largeSpacing
    hoverEnabled: true
    focusPolicy: Qt.NoFocus
    onHoveredChanged: if (hovered) ListView.view.currentIndex = index
    onClicked: {
        ListView.view.model.trigger(index, "", null);
        launcher.expanded = false;
    }

    contentItem: RowLayout {
        spacing: Kirigami.Units.largeSpacing
        Kirigami.Icon {
            implicitWidth: Kirigami.Units.iconSizes.medium
            implicitHeight: implicitWidth
            source: result.model.decoration
        }
        ColumnLayout {
            spacing: 0
            PC3.Label {
                Layout.fillWidth: true
                text: result.text
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.weight: Font.Medium
            }
            PC3.Label {
                Layout.fillWidth: true
                visible: text.length > 0
                text: result.model.description ?? ""
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font: Kirigami.Theme.smallFont
                opacity: 0.7
            }
        }
        PC3.Label {
            text: result.model.group ?? ""
            font: Kirigami.Theme.smallFont
            opacity: 0.6
        }
    }
    background: Rectangle {
        radius: Kirigami.Units.largeSpacing
        color: result.current ? Qt.alpha(Kirigami.Theme.highlightColor, 0.16) : "transparent"
    }
}
