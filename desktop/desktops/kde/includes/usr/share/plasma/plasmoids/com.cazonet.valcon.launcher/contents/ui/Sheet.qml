import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import org.kde.coreaddons as KCoreAddons
import org.kde.kirigami as Kirigami
import org.kde.kitemmodels as KItemModels
import org.kde.plasma.components as PC3
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.extras as PlasmaExtras
import org.kde.plasma.plasmoid
import org.kde.plasma.private.kicker as Kicker
import org.kde.plasma.private.sessions as Sessions
import com.cazonet.valcon as Valcon
import com.cazonet.valcon.system as System

// The Start menu: the search, below it the groups at the left and the applications of the chosen one in a
// grid, and at the bottom the user and what ends the work. It opens with the pinned applications.
// Everything can be reached with the arrow keys while the search field keeps the focus.
FocusScope {
    id: sheet

    // In Arabic, Hebrew, Persian and Urdu everything stands the other way round, as in the bar.
    readonly property bool mirrored: Qt.application.layoutDirection === Qt.RightToLeft
    LayoutMirroring.enabled: mirrored
    LayoutMirroring.childrenInherit: true

    readonly property bool searching: launcher.query.trim().length > 0
    readonly property real size: Kirigami.Theme.defaultFont.pointSize
    readonly property int margin: 22
    readonly property int beside: 196      // for the groups
    readonly property int gap: 8           // around the card
    readonly property int high: 20 + search.height + 14 + Math.max(groups.contentHeight, 4 * 110) + 12 + foot.height + 2 * gap
    readonly property int columns: Math.max(2, Math.floor(pages.width / 124))
    readonly property color line: Kirigami.ColorUtils.linearInterpolation(Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, 0.14)
    // Where the bar is: the card comes from there.
    readonly property int fromX: Plasmoid.location === PlasmaCore.Types.LeftEdge ? -1 : Plasmoid.location === PlasmaCore.Types.RightEdge ? 1 : 0
    readonly property int fromY: Plasmoid.location === PlasmaCore.Types.TopEdge ? -1 : Plasmoid.location === PlasmaCore.Types.BottomEdge ? 1 : 0
    property Item current      // the entry that Enter starts
    onCurrentChanged: if (current) search.Accessible.announce(current.Accessible.name)     // the focus stays in the search
    property int group: -1     // whose applications show, see Group.qml
    property var pinned: []    // the pinned applications that are installed
    property int turn          // counts up when applications came or went: the lists are new ones then
    property bool pointing     // the pointer moved since the last key: only then it selects

    onGroupChanged: {
        pages.contentY = 0;
        if (!current?.isGroup) current = null;
    }

    // What of the pinned applications is on this computer, in the user's order.
    function pin() {
        const known = {};
        for (let i = 0; i < everything.count; i++) {
            const tile = everything.itemAt(i);
            if (tile) known[tile.app] = tile;
        }
        pinned = Plasmoid.configuration.favorites.filter(app => app in known).map(app => {
            const { favoriteId, display, decoration, url } = known[app].entry;
            return { favoriteId, display, decoration, url };
        });
    }
    Connections {
        target: Plasmoid.configuration
        function onValueChanged(key) {
            if (key === "favorites") sheet.pin();
        }
    }
    Component.onCompleted: pin()
    Connections {
        target: launcher.rootModel
        function onRefreshed() {
            sheet.turn++;
            if (sheet.group >= names.count) sheet.group = -1;
        }
    }

    function appear() {
        group = -1;
        pages.contentY = groups.contentY = 0;
        pointing = pointer.known = false;
        current = null;
        search.forceActiveFocus();
        slide.restart();
    }

    // The entry that lies next to the current one in the direction of a key.
    function move(dx, dy) {
        pointing = false;
        const toGroups = mirrored ? 1 : -1;     // the way to the groups: they are at the start
        const inGroups = Boolean(current?.visible && current.isGroup);
        if (inGroups && dx !== -toGroups) {     // Up and down open the groups on the way.
            const next = Math.max(-1, Math.min(names.count - 1, group + dy));
            current = groups.item(next);
            group = next;
            groups.show(current);
            return;
        }
        // Without a place to start from, it goes to the first application.
        const from = current?.visible && !inGroups ? current.mapToItem(sheet, current.width / 2, current.height / 2) : null;
        let best = null, least = Infinity;
        const look = item => {
            if (!item.visible) {
                return;
            }
            if (item.isEntry) {
                const at = item.mapToItem(sheet, item.width / 2, item.height / 2);
                const ahead = from ? (at.x - from.x) * dx + (at.y - from.y) * dy : at.y * 4 - at.x * toGroups;
                const aside = from ? Math.abs((at.x - from.x) * dy) + Math.abs((at.y - from.y) * dx) : 0;
                if ((ahead > 1 || !from) && ahead + aside * 3 < least) {
                    least = ahead + aside * 3;
                    best = item;
                }
                return;
            }
            for (const child of item.children) {
                look(child);
            }
        };
        look(content);
        if (best) {
            current = best;
            pages.show(best);
        } else if (dx === toGroups && from) {
            current = groups.item(group);
        }
    }

    NumberAnimation {
        id: slide
        target: body
        property: "shift"
        from: 1
        to: 0
        duration: Kirigami.Units.longDuration
        easing.type: Easing.OutCubic
    }

    Sessions.SessionManagement { id: session }

    HoverHandler {
        id: pointer
        property bool known
        property point last
        onPointChanged: {
            const at = point.scenePosition;
            if (known && (at.x !== last.x || at.y !== last.y)) {
                sheet.pointing = true;
            }
            known = true;
            last = at;
        }
    }

    Keys.onEscapePressed: sheet.searching ? launcher.query = "" : launcher.close()

    Item {
        id: body
        property real shift
        x: sheet.gap + Math.round(24 * sheet.fromX * shift)
        y: sheet.gap + Math.round(24 * sheet.fromY * shift)
        width: parent.width - 2 * sheet.gap
        height: parent.height - 2 * sheet.gap
        opacity: 1 - shift

        Valcon.Card {
            anchors.fill: parent
            radius: 18
            cut: 0
        }

        PC3.TextField {
            id: search
            anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 20; leftMargin: sheet.margin; rightMargin: sheet.margin }
            height: 42
            focus: true
            leftPadding: sheet.mirrored ? 14 : 46
            rightPadding: sheet.mirrored ? 46 : 14
            font { pointSize: sheet.size * 1.1; weight: Font.Normal }
            placeholderText: i18n("Search apps, files and settings")
            text: launcher.query
            onTextEdited: launcher.query = text
            Accessible.name: placeholderText
            Keys.onDownPressed: sheet.searching ? results.move(1) : sheet.move(0, 1)
            Keys.onUpPressed: sheet.searching ? results.move(-1) : sheet.move(0, -1)
            Keys.onLeftPressed: event => sheet.searching || !sheet.current ? event.accepted = false : sheet.move(-1, 0)
            Keys.onRightPressed: event => sheet.searching || !sheet.current ? event.accepted = false : sheet.move(1, 0)
            onAccepted: sheet.searching ? results.accept() : sheet.current?.start()
            background: Rectangle {
                radius: 12
                color: Qt.alpha(Kirigami.Theme.textColor, 0.045)
                border { width: 1; color: Qt.alpha(Kirigami.Theme.highlightColor, 0.6) }
                Valcon.LineIcon {
                    anchors { left: parent.left; leftMargin: 15; verticalCenter: parent.verticalCenter }
                    width: 20
                    height: 20
                    line: "search"
                    color: Kirigami.Theme.highlightColor
                }
            }
        }

        Results {
            id: results
            anchors { top: search.bottom; topMargin: 14 + come; bottom: foot.top; bottomMargin: 8; left: parent.left; right: parent.right; leftMargin: sheet.margin; rightMargin: sheet.margin }
            visible: sheet.searching
            // The results rise into their place when the search begins.
            property int come: sheet.searching ? 0 : 24
            opacity: sheet.searching ? 1 : 0
            Behavior on come { enabled: sheet.searching; NumberAnimation { duration: Kirigami.Units.longDuration; easing.type: Easing.OutCubic } }
            Behavior on opacity { enabled: sheet.searching; NumberAnimation { duration: Kirigami.Units.longDuration } }
        }

        // The groups
        Flickable {
            id: groups
            anchors { top: search.bottom; topMargin: 14; bottom: foot.top; bottomMargin: 12; left: parent.left; leftMargin: sheet.margin - 6 }
            width: sheet.beside - sheet.margin
            visible: !sheet.searching
            clip: interactive
            contentHeight: list.height
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height

            function item(number) {
                return number < 0 ? first : names.itemAt(number);
            }
            function show(item) {
                contentY = Math.max(0, Math.min(contentHeight - height, Math.min(item.y, Math.max(contentY, item.y + item.height - height))));
            }

            Column {
                id: list
                width: groups.width
                Group {
                    id: first
                    width: list.width
                    number: -1
                    text: i18n("Pinned")
                    line: "pin"
                }
                Repeater {
                    id: names
                    model: launcher.rootModel
                    delegate: Group {
                        required property int index
                        required property var model
                        // By the icon that the group has in the menu file
                        readonly property var lines: ({
                            "security-high": "shield-check", "utilities-terminal": "radar-2", "applications-games": "device-gamepad-2",
                            "applications-internet": "world", "applications-office": "briefcase", "applications-graphics": "palette",
                            "applications-multimedia": "movie", "applications-development": "code", "applications-education": "book",
                            "applications-utilities": "calculator", "applications-system": "settings"
                        })
                        width: list.width
                        number: index
                        text: index ? model.display ?? "" : i18n("All apps")
                        line: index ? lines[String(model.decoration).replace("-symbolic", "")] ?? "folder" : "layout-grid"
                    }
                }
            }
        }
        Rectangle {
            anchors { top: groups.top; bottom: groups.bottom; left: parent.left; leftMargin: sheet.beside + 4 }
            width: 1
            visible: groups.visible
            color: sheet.line
        }

        // The applications
        Flickable {
            id: pages
            anchors { top: groups.top; bottom: groups.bottom; left: parent.left; right: parent.right; leftMargin: sheet.beside + 12; rightMargin: sheet.margin - 8 }
            visible: !sheet.searching
            clip: interactive
            contentHeight: content.height
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height
            // Beside the applications, in the menu's edge: over them it would cross the names in the last column.
            PC3.ScrollBar.vertical: PC3.ScrollBar {
                parent: pages.parent
                x: sheet.mirrored ? pages.x - width + 2 : pages.x + pages.width - 2
                y: pages.y
                height: pages.height
                visible: pages.visible && pages.interactive
            }

            function show(item) {
                const top = item.mapToItem(content, 0, 0).y;
                contentY = Math.max(0, Math.min(contentHeight - height, Math.min(top, Math.max(contentY, top + item.height - height))));
            }

            Column {
                id: content
                width: pages.width

                Grid {
                    visible: sheet.group < 0
                    columns: sheet.columns
                    Repeater {
                        model: sheet.pinned
                        delegate: AppTile {
                            required property var modelData
                            entry: modelData
                            width: Math.floor(content.width / sheet.columns)
                            onStarted: everything.act(app, "")
                            onToDesktop: everything.act(app, "addToDesktop")
                        }
                    }
                }
                Apps {
                    id: everything
                    visible: sheet.group === 0
                    sourceModel: sheet.turn >= 0 ? launcher.rootModel.modelForRow(0) : null
                    // Until all tiles of a new list are there
                    onChanged: Qt.callLater(sheet.pin)
                    // Do something with an application of this list, which has all of them.
                    function act(app, name) {
                        for (let i = 0; i < count; i++) {
                            if (itemAt(i)?.app === app) return itemAt(i).act(name);
                        }
                    }
                }
                Apps {
                    visible: sheet.group > 0
                    sourceModel: visible && sheet.turn >= 0 ? launcher.rootModel.modelForRow(sheet.group) : null
                }
                Text {
                    visible: sheet.group < 0 && sheet.pinned.length === 0
                    width: parent.width
                    topPadding: 190
                    horizontalAlignment: Text.AlignHCenter
                    text: i18n("Right-click an app to pin it here")
                    color: Kirigami.Theme.disabledTextColor
                    renderType: Text.NativeRendering
                    font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 1.08 }
                }
            }
        }

        // Who works here, and what ends the work
        Item {
            id: foot
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
            height: 60
            Rectangle {
                x: 1
                width: parent.width - 2
                height: parent.height - 1
                color: Qt.alpha(Kirigami.Theme.textColor, 0.035)
                bottomLeftRadius: 17
                bottomRightRadius: 17
                Rectangle { width: parent.width; height: 1; color: sheet.line }
            }
            Rectangle {
                id: face
                anchors { left: parent.left; leftMargin: sheet.margin; verticalCenter: parent.verticalCenter }
                width: 34
                height: 34
                radius: 17
                color: Qt.alpha(Kirigami.Theme.highlightColor, 0.14)
                border { width: 1; color: Kirigami.Theme.highlightColor }
                Text {
                    anchors.centerIn: parent
                    text: name.text.charAt(0).toUpperCase()
                    textFormat: Text.PlainText
                    color: Kirigami.Theme.highlightColor
                    renderType: Text.NativeRendering
                    font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 1.1; weight: Font.DemiBold }
                }
            }
            Text {
                id: name
                anchors { left: face.right; leftMargin: 12; right: power.left; rightMargin: 12; verticalCenter: parent.verticalCenter }
                text: user.fullName || user.loginName
                horizontalAlignment: Text.AlignLeft
                textFormat: Text.PlainText
                elide: Text.ElideRight
                color: Kirigami.Theme.textColor
                renderType: Text.NativeRendering
                font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 1.08; weight: Font.Medium }
            }
            Row {
                id: power
                anchors { right: parent.right; rightMargin: sheet.margin - 10; verticalCenter: parent.verticalCenter }
                spacing: 2
                PowerButton { line: "lock"; text: i18n("Lock"); visible: session.canLock; onClicked: act(() => session.lock()) }
                PowerButton { line: "logout"; text: i18n("Log out"); visible: session.canLogout; onClicked: act(() => session.requestLogout()) }
                PowerButton { line: "moon"; text: i18n("Sleep"); visible: session.canSuspend; onClicked: act(() => session.suspend()) }
                PowerButton { line: "refresh"; text: i18n("Restart"); visible: session.canReboot; onClicked: act(() => session.requestReboot()) }
                PowerButton { line: "power"; text: i18n("Shut down"); visible: session.canShutdown; onClicked: act(() => session.requestShutdown()) }
            }
        }
    }

    // An application's menu, and dragging it to the desktop
    readonly property Kicker.DragHelper drag: Kicker.DragHelper { dragIconSize: 48 }
    property AppTile asked
    function menu(tile, x, y) {
        asked = tile;
        appMenu.visualParent = tile;
        appMenu.open(x, y);
    }
    PlasmaExtras.Menu {
        id: appMenu
        PlasmaExtras.MenuItem {
            readonly property var favorites: Plasmoid.configuration.favorites
            readonly property string app: sheet.asked?.app ?? ""
            readonly property bool pinned: favorites.includes(app)
            visible: Boolean(app)
            text: pinned ? i18n("Remove from Pinned") : i18n("Pin to the Start menu")
            icon: pinned ? "window-unpin" : "window-pin"
            onClicked: Plasmoid.configuration.favorites = pinned ? favorites.filter(known => known !== app) : [...favorites, app]
        }
        PlasmaExtras.MenuItem {
            visible: Boolean(sheet.asked?.app)
            text: i18n("Add to the desktop")
            icon: "user-desktop"
            onClicked: sheet.asked.toDesktop()
        }
        PlasmaExtras.MenuItem {
            // The applications of the bar are kept by the widget com.cazonet.valcon.tasks.
            readonly property var bar: System.Shell.kept
            readonly property string address: `applications:${sheet.asked?.app ?? ""}`
            readonly property bool kept: bar?.launchers.includes(address) ?? false
            visible: Boolean(bar) && Boolean(sheet.asked?.app)
            text: kept ? i18n("Remove from the dock") : i18n("Keep in the dock")
            icon: kept ? "window-unpin" : "window-pin"
            onClicked: bar.launchers = kept ? bar.launchers.filter(known => known !== address)
                                                          : [...bar.launchers, address]
        }
    }

    KCoreAddons.KUser { id: user }

    // All applications of a list, by name
    component Apps: Grid {
        id: apps
        property alias sourceModel: byName.sourceModel
        readonly property alias count: tiles.count
        signal changed()
        function itemAt(index) {
            return tiles.itemAt(index);
        }

        columns: sheet.columns
        KItemModels.KSortFilterProxyModel {
            id: byName
            sortRoleName: "display"
            sortCaseSensitivity: Qt.CaseInsensitive
        }
        Repeater {
            id: tiles
            model: byName
            onItemAdded: apps.changed()
            onItemRemoved: apps.changed()
            delegate: AppTile {
                function act(name) {
                    byName.sourceModel.trigger(byName.mapToSource(byName.index(index, 0)).row, name, null);
                }
                width: Math.floor(content.width / sheet.columns)
                onStarted: act("")
                onToDesktop: act("addToDesktop")
            }
        }
    }

    component PowerButton: PC3.AbstractButton {
        id: button
        property string line
        function act(action) {
            launcher.close();
            action();
        }
        width: 42
        height: 42
        hoverEnabled: true
        Accessible.name: text
        contentItem: Item {
            Valcon.LineIcon {
                anchors.centerIn: parent
                width: 21
                height: 21
                line: button.line
                color: Qt.alpha(Kirigami.Theme.textColor, button.hovered || button.visualFocus ? 1 : 0.8)
            }
        }
        background: Rectangle {
            radius: width / 2
            color: Qt.alpha(Kirigami.Theme.textColor, button.hovered || button.visualFocus ? 0.1 : 0)
        }
        PC3.ToolTip { text: button.text }
    }
}
