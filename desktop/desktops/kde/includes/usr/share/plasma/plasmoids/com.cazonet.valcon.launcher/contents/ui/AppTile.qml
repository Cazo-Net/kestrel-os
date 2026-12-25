import QtQuick
import org.kde.kirigami as Kirigami
import com.cazonet.valcon as Valcon

// One application in the launcher: its icon with the name below. The chosen one lies on a lit card.
// What it needs only when used (menu, dragging) belongs to the sheet, once for all of them.
MouseArea {
    id: tile

    required property int index
    required property var model
    property var entry: model
    readonly property bool isEntry: true
    readonly property string app: String(entry.favoriteId ?? "").replace(/^applications:/, "")
    readonly property bool chosen: sheet.current === tile

    signal started()
    signal toDesktop()
    // The open sheet has the keyboard, and KWin gives it to the new window only from there. So close last.
    function start() {
        started();
        launcher.close();
    }

    height: Math.max(110, sheet.size * 8.4)     // two lines of large letters need more
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.RightButton
    preventStealing: true
    onContainsMouseChanged: if (containsMouse && sheet.pointing) sheet.current = tile
    onClicked: mouse => mouse.button === Qt.RightButton ? sheet.menu(tile, mouse.x, mouse.y) : start()
    Accessible.role: Accessible.MenuItem
    Accessible.name: entry.display ?? ""

    // It can be dragged to the desktop.
    property point from
    onPressed: mouse => from = mouse.button === Qt.LeftButton ? Qt.point(mouse.x, mouse.y) : Qt.point(-1, -1)
    onPositionChanged: mouse => {
        if (sheet.pointing) {
            sheet.current = tile;
        }
        if (pressed && from.x >= 0 && sheet.drag.isDrag(from.x, from.y, mouse.x, mouse.y)) {
            from = Qt.point(-1, -1);
            sheet.drag.startDrag(tile, entry.url, entry.decoration);
        }
    }

    Loader {
        anchors { fill: parent; margins: 3 }
        active: tile.chosen
        sourceComponent: Valcon.Card { radius: 14; cut: 0; warm: 0.3; solid: false }
    }
    Kirigami.Icon {
        id: icon
        anchors.horizontalCenter: parent.horizontalCenter
        y: tile.chosen ? 8 : 11     // it rises a little
        Behavior on y { NumberAnimation { duration: Kirigami.Units.shortDuration; easing.type: Easing.OutCubic } }
        width: 48
        height: width
        source: tile.entry.decoration
        roundToIconSize: false
        animated: false
    }
    Text {
        anchors { top: parent.top; topMargin: 65; left: parent.left; right: parent.right; margins: 7 }
        text: tile.entry.display ?? ""
        textFormat: Text.PlainText
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        maximumLineCount: 2
        lineHeight: 0.92
        elide: Text.ElideRight
        color: Kirigami.Theme.textColor
        renderType: Text.NativeRendering
        font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 0.98; weight: Font.Medium }
    }
}
