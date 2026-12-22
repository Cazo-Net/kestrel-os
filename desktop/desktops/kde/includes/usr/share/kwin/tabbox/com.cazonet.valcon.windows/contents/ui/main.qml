// The window switcher, Alt+Tab. A list has room for whole titles, which tell ten terminals apart.
// Small pictures of them would all look the same, and without 3D graphics there are none.
import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.kwin as KWin
import com.cazonet.valcon as Valcon

KWin.TabBoxSwitcher {
    id: switcher

    Instantiator {
        active: switcher.visible
        delegate: Window {
            id: sheet

            readonly property rect area: switcher.screenGeometry
            readonly property int row: 52
            readonly property int edge: 12
            readonly property color ground: Kirigami.Theme.backgroundColor
            readonly property color ink: Kirigami.Theme.textColor

            function layer(share) {   // the text's color over the background
                return Qt.tint(ground, Qt.alpha(ink, share));
            }

            flags: Qt.Popup | Qt.FramelessWindowHint
            color: "transparent"
            visible: true
            width: Math.min(660, area.width - 48)
            height: Math.max(1, Math.min(list.count, Math.floor(area.height * 0.7 / row))) * row + 2 * edge
            x: area.x + Math.round((area.width - width) / 2)
            y: area.y + Math.round((area.height - height) / 2)

            Valcon.Cut {
                anchors.fill: parent
                corner: 22
                color: sheet.layer(0.2)
            }
            Valcon.Cut {
                anchors { fill: parent; margins: 1 }
                corner: 22
                color: sheet.layer(0.012)
            }
            ListView {
                id: list
                anchors { fill: parent; margins: sheet.edge }
                focus: true
                clip: true
                model: switcher.model
                currentIndex: switcher.currentIndex
                onCurrentIndexChanged: switcher.currentIndex = currentIndex
                keyNavigationWraps: true
                boundsBehavior: Flickable.StopAtBounds
                highlightMoveDuration: 0

                delegate: MouseArea {
                    id: entry
                    required property int index
                    required property string caption
                    required property var icon
                    required property bool minimized
                    readonly property bool current: ListView.isCurrentItem
                    readonly property color ink: current ? Kirigami.Theme.highlightedTextColor : sheet.ink
                    // A window's title ends with the name of its app.
                    readonly property var words: caption.match(/^(.*\S)\s+[—–-]\s+([^—–]+)$/) ?? [caption, caption, ""]

                    width: list.width
                    height: sheet.row
                    onClicked: switcher.model.activate(index)
                    Accessible.role: Accessible.ListItem
                    Accessible.name: caption

                    Valcon.Cut {
                        anchors.fill: parent
                        visible: entry.current
                        corner: 16
                        color: Kirigami.Theme.highlightColor
                    }
                    Kirigami.Icon {
                        id: tile
                        x: 12
                        anchors.verticalCenter: parent.verticalCenter
                        width: 32
                        height: 32
                        source: entry.icon
                        opacity: entry.minimized ? 0.5 : 1
                    }
                    Text {
                        anchors { left: tile.right; leftMargin: 14; right: app.left; rightMargin: 16; verticalCenter: parent.verticalCenter }
                        text: entry.words[1]
                        textFormat: Text.PlainText
                        elide: Text.ElideMiddle
                        color: entry.minimized && !entry.current ? Qt.alpha(entry.ink, 0.65) : entry.ink
                        font { family: Kirigami.Theme.defaultFont.family; pointSize: Kirigami.Theme.defaultFont.pointSize * 1.15; weight: entry.current ? Font.DemiBold : Font.Normal }
                    }
                    Text {
                        id: app
                        anchors { right: parent.right; rightMargin: 24; verticalCenter: parent.verticalCenter }
                        text: entry.words[2]
                        textFormat: Text.PlainText
                        color: Qt.alpha(entry.ink, 0.7)
                        font: Kirigami.Theme.defaultFont
                    }
                }
            }
            Text {
                anchors.centerIn: parent
                visible: list.count === 0
                text: i18n("No open windows")
                color: Qt.alpha(sheet.ink, 0.65)
                font: Kirigami.Theme.defaultFont
            }
        }
    }
}
