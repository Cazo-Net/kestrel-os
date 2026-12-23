import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.extras as PlasmaExtras
import org.kde.plasma.plasmoid
import org.kde.plasma.private.kicker as Kicker
import com.cazonet.valcon as Valcon
import com.cazonet.valcon.system as System

// One application in the launcher: its icon with the name below. The chosen one lies on a lit card.
MouseArea {
    id: tile

    required property int index
    required property var model
    readonly property bool isEntry: true
    readonly property string app: String(model.favoriteId ?? "").replace(/^applications:/, "")
    readonly property bool chosen: sheet.current === tile

    signal started()
    signal toDesktop()
    // The open sheet has the keyboard, and KWin gives it to the new window only from there. So close last.
    function start() {
        started();
        launcher.close();
    }

    height: 110
    hoverEnabled: true
    acceptedButtons: Qt.LeftButton | Qt.RightButton
    preventStealing: true
    onContainsMouseChanged: if (containsMouse && sheet.pointing) sheet.current = tile
    onClicked: mouse => mouse.button === Qt.RightButton ? menu.open(mouse.x, mouse.y) : start()
    Accessible.role: Accessible.MenuItem
    Accessible.name: model.display ?? ""

    // It can be dragged to the desktop.
    property point from
    onPressed: mouse => from = mouse.button === Qt.LeftButton ? Qt.point(mouse.x, mouse.y) : Qt.point(-1, -1)
    onPositionChanged: mouse => {
        if (sheet.pointing) {
            sheet.current = tile;
        }
        if (pressed && from.x >= 0 && drag.isDrag(from.x, from.y, mouse.x, mouse.y)) {
            from = Qt.point(-1, -1);
            drag.startDrag(tile, model.url, model.decoration);
        }
    }
    Kicker.DragHelper { id: drag; dragIconSize: 48 }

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
        source: tile.model.decoration
        roundToIconSize: false
        animated: false
    }
    Text {
        anchors { top: parent.top; topMargin: 65; left: parent.left; right: parent.right; margins: 7 }
        text: tile.model.display ?? ""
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

    PlasmaExtras.Menu {
        id: menu
        visualParent: tile
        PlasmaExtras.MenuItem {
            visible: tile.app.length > 0
            text: i18n("Add to the desktop")
            icon: "user-desktop"
            onClicked: tile.toDesktop()
        }
        PlasmaExtras.MenuItem {
            // The applications of the bar are kept by the widget com.cazonet.valcon.tasks.
            readonly property var bar: System.Shell.kept
            readonly property string address: `applications:${tile.app}`
            readonly property bool kept: bar?.launchers.includes(address) ?? false
            visible: Boolean(bar) && tile.app.length > 0
            text: kept ? i18n("Remove from the dock") : i18n("Keep in the dock")
            icon: kept ? "window-unpin" : "window-pin"
            onClicked: bar.launchers = kept ? bar.launchers.filter(known => known !== address)
                                                          : [...bar.launchers, address]
        }
    }
}
