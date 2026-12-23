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
            readonly property color ink: Kirigami.Theme.textColor

            flags: Qt.Popup | Qt.FramelessWindowHint
            color: "transparent"
            visible: true
            width: Math.min(660, area.width - 48)
            height: Math.max(1, Math.min(list.count, Math.floor(area.height * 0.7 / row))) * row + 2 * edge
            x: area.x + Math.round((area.width - width) / 2)
            y: area.y + Math.round((area.height - height) / 2)

            Valcon.Card {
                anchors.fill: parent
                radius: 18
                cut: 0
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
                    // A window's title ends with the name of its app.
                    readonly property var words: caption.match(/^(.*\S)\s+[—–-]\s+([^—–]+)$/) ?? [caption, caption, ""]

                    width: list.width
                    height: sheet.row
                    onClicked: switcher.model.activate(index)
                    Accessible.role: Accessible.ListItem
                    Accessible.name: caption

                    Valcon.Card {
                        anchors.fill: parent
                        visible: entry.current
                        radius: 12
                        cut: 0
                        warm: 0.3
                        solid: false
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
                        color: entry.minimized && !entry.current ? Qt.alpha(sheet.ink, 0.65) : sheet.ink
                        font { family: Kirigami.Theme.defaultFont.family; pointSize: Kirigami.Theme.defaultFont.pointSize * 1.15; weight: entry.current ? Font.DemiBold : Font.Normal }
                    }
                    Text {
                        id: app
                        anchors { right: parent.right; rightMargin: 24; verticalCenter: parent.verticalCenter }
                        text: entry.words[2] === "Konsole" ? "Terminal" : entry.words[2]
                        textFormat: Text.PlainText
                        color: Qt.alpha(sheet.ink, 0.7)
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
