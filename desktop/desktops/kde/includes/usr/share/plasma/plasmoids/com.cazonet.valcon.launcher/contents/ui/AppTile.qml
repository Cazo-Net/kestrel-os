import QtQuick
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3
import org.kde.plasma.extras as PlasmaExtras

// One application in the grid. Right-click pins or unpins it.
Item {
    id: tile
    required property int index
    required property var model
    readonly property bool current: GridView.isCurrentItem
    readonly property bool pointed: area.containsMouse && menu.pointing
    onPointedChanged: if (pointed) GridView.view.currentIndex = index
    readonly property var favorites: launcher.rootModel.favoritesModel
    readonly property string favoriteId: model.favoriteId ?? ""

    Accessible.role: Accessible.MenuItem
    Accessible.name: model.display ?? ""

    Rectangle {
        anchors { fill: parent; margins: Kirigami.Units.smallSpacing / 2 }
        radius: Kirigami.Units.largeSpacing * 1.25
        color: Qt.alpha(Kirigami.Theme.textColor, tile.current || area.containsMouse ? 0.09 : 0)
        border.width: tile.current ? 1 : 0
        border.color: Qt.alpha(Kirigami.Theme.highlightColor, 0.7)
        Behavior on color { ColorAnimation { duration: Kirigami.Units.shortDuration } }
    }
    Kirigami.Icon {
        id: icon
        anchors { top: parent.top; topMargin: Kirigami.Units.largeSpacing * 1.25; horizontalCenter: parent.horizontalCenter }
        width: Kirigami.Units.iconSizes.large
        height: width
        source: tile.model.decoration
        scale: area.pressed ? 0.92 : area.containsMouse ? 1.06 : 1
        Behavior on scale { NumberAnimation { duration: Kirigami.Units.shortDuration; easing.type: Easing.OutCubic } }
    }
    PC3.Label {
        anchors { top: icon.bottom; topMargin: Kirigami.Units.smallSpacing; left: parent.left; right: parent.right; margins: Kirigami.Units.smallSpacing * 1.5 }
        text: tile.model.display ?? ""
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        maximumLineCount: 2
        elide: Text.ElideRight
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        onClicked: mouse => {
            if (mouse.button === Qt.RightButton) {
                if (tile.favoriteId) {
                    actions.open(mouse.x, mouse.y);
                }
            } else {
                tile.GridView.view.model.trigger(tile.index, "", null);
                launcher.expanded = false;
            }
        }
    }
    PlasmaExtras.Menu {
        id: actions
        visualParent: tile
        PlasmaExtras.MenuItem {
            readonly property bool pinned: tile.favoriteId && tile.favorites.isFavorite(tile.favoriteId)
            text: pinned ? i18n("Unpin from launcher") : i18n("Pin to launcher")
            icon: pinned ? "window-unpin" : "window-pin"
            onClicked: pinned ? tile.favorites.removeFavorite(tile.favoriteId) : tile.favorites.addFavorite(tile.favoriteId)
        }
    }
}
