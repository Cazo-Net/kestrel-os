import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes
import org.kde.coreaddons as KCoreAddons
import org.kde.kirigami as Kirigami
import org.kde.kitemmodels as KItemModels
import org.kde.plasma.components as PC3
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.private.sessions as Sessions
import com.cazonet.valcon as Valcon

// The launcher's sheet. Everything in it can be reached with the arrow keys while the search
// field keeps the focus.
FocusScope {
    id: sheet

    readonly property bool searching: launcher.query.trim().length > 0
    readonly property real size: Kirigami.Theme.defaultFont.pointSize
    readonly property int margin: width > 900 ? 44 : 28
    readonly property int columns: Math.max(3, Math.floor((width - 2 * margin + 28) / 132))
    readonly property color line: Kirigami.ColorUtils.linearInterpolation(Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, 0.14)
    readonly property bool mirrored: Plasmoid.location === PlasmaCore.Types.RightEdge
    property Item current      // the entry that Enter starts
    property int group         // 0: all applications, then the groups of the menu
    property bool pointing     // the pointer moved since the last key: only then it selects

    function appear() {
        pages.contentY = 0;
        pointing = pointer.known = false;
        current = null;
        group = 0;
        search.forceActiveFocus();
        slide.restart();
    }

    // The entry that lies next to the current one in the direction of a key.
    function move(dx, dy) {
        pointing = false;
        const from = current?.visible ? current.mapToItem(sheet, current.width / 2, current.height / 2) : null;
        let best = null, least = Infinity;
        const look = item => {
            if (!item.visible) {
                return;
            }
            if (item.isEntry) {
                const at = item.mapToItem(sheet, item.width / 2, item.height / 2);
                // The first key goes to the applications, past the row with the groups.
                const ahead = from ? (at.x - from.x) * dx + (at.y - from.y) * dy : at.y * 4 + at.x + (item.isGroup ? 1e5 : 0);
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
        look(groups);
        look(content);
        if (best) {
            current = best;
            if (!best.isGroup) {
                pages.show(best);
            }
        }
    }

    NumberAnimation {
        id: slide
        target: body
        property: "x"
        from: sheet.mirrored ? 40 : -40
        to: 0
        duration: Kirigami.Units.shortDuration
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

    // The sheet with its corner cut off.
    Shape {
        anchors.fill: parent
        transform: Scale { origin.x: sheet.width / 2; xScale: sheet.mirrored ? -1 : 1 }
        ShapePath {
            fillColor: Kirigami.ColorUtils.linearInterpolation(Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, 0.012)
            strokeWidth: -1
            PathMove { x: 0; y: 0 }
            PathLine { x: sheet.width; y: 0 }
            PathLine { x: sheet.width; y: sheet.height - 90 }
            PathLine { x: sheet.width - 90; y: sheet.height }
            PathLine { x: 0; y: sheet.height }
        }
        ShapePath {
            strokeColor: sheet.line
            strokeWidth: 1
            fillColor: "transparent"
            PathMove { x: sheet.width - 0.5; y: 0 }
            PathLine { x: sheet.width - 0.5; y: sheet.height - 90 }
            PathLine { x: sheet.width - 90; y: sheet.height - 0.5 }
        }
    }

    Item {
        id: body
        width: parent.width
        height: parent.height

        PC3.TextField {
            id: search
            anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: sheet.margin; rightMargin: sheet.margin; topMargin: sheet.height > 900 ? 40 : 20 }
            height: 64
            focus: true
            leftPadding: 62
            rightPadding: 20
            font { pointSize: sheet.size * 1.55; weight: Font.Normal }
            placeholderText: i18n("Type to search everything")
            text: launcher.query
            onTextEdited: launcher.query = text
            Accessible.name: placeholderText
            Keys.onDownPressed: sheet.searching ? results.move(1) : sheet.move(0, 1)
            Keys.onUpPressed: sheet.searching ? results.move(-1) : sheet.move(0, -1)
            Keys.onLeftPressed: event => sheet.searching || !sheet.current ? event.accepted = false : sheet.move(-1, 0)
            Keys.onRightPressed: event => sheet.searching || !sheet.current ? event.accepted = false : sheet.move(1, 0)
            onAccepted: sheet.searching ? results.accept() : sheet.current?.start()
            background: Rectangle {
                radius: 14
                color: Qt.alpha(Kirigami.Theme.textColor, 0.045)
                border { width: 1; color: Qt.alpha(Kirigami.Theme.highlightColor, 0.6) }
                Valcon.LineIcon {
                    x: 20
                    anchors.verticalCenter: parent.verticalCenter
                    width: 26
                    height: 26
                    line: "search"
                    color: Kirigami.Theme.highlightColor
                }
            }
        }

        // All applications, or one group of them
        Row {
            id: groups
            anchors { left: parent.left; leftMargin: sheet.margin; top: search.bottom; topMargin: 18 }
            spacing: 8
            visible: !sheet.searching
            Repeater {
                model: launcher.rootModel.count
                delegate: MouseArea {
                    id: pill
                    required property int index
                    readonly property bool isEntry: true
                    readonly property bool isGroup: true
                    readonly property bool chosen: sheet.group === index
                    function start() {
                        sheet.group = index;
                        pages.contentY = 0;
                    }
                    width: name.width + 32
                    height: 36
                    hoverEnabled: true
                    onClicked: {
                        sheet.current = null;
                        start();
                    }
                    Accessible.role: Accessible.RadioButton
                    Accessible.name: name.text
                    Accessible.checked: chosen
                    Rectangle {
                        anchors.fill: parent
                        radius: height / 2
                        color: pill.chosen ? Qt.alpha(Kirigami.Theme.highlightColor, 0.2) : Qt.alpha(Kirigami.Theme.textColor, pill.containsMouse ? 0.09 : 0.045)
                        border { width: 1; color: pill.chosen || sheet.current === pill ? Kirigami.Theme.highlightColor : "transparent" }
                    }
                    Text {
                        id: name
                        anchors.centerIn: parent
                        text: pill.index === 0 ? i18n("All apps") : launcher.rootModel.data(launcher.rootModel.index(pill.index, 0), Qt.DisplayRole) ?? ""
                        textFormat: Text.PlainText
                        color: Kirigami.Theme.textColor
                        renderType: Text.NativeRendering
                        font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size; weight: pill.chosen ? Font.DemiBold : Font.Normal }
                    }
                }
            }
        }

        Results {
            id: results
            anchors { top: search.bottom; topMargin: 20; bottom: power.top; left: parent.left; right: parent.right; leftMargin: sheet.margin; rightMargin: sheet.margin }
            visible: sheet.searching
        }

        Flickable {
            id: pages
            anchors { top: groups.bottom; topMargin: 16; bottom: power.top; left: parent.left; right: parent.right; leftMargin: sheet.margin - 14; rightMargin: sheet.margin - 14 }
            visible: !sheet.searching
            clip: contentHeight > height
            contentHeight: content.height
            boundsBehavior: Flickable.StopAtBounds
            interactive: contentHeight > height
            PC3.ScrollBar.vertical: PC3.ScrollBar {}

            function show(item) {
                const top = item.mapToItem(content, 0, 0).y;
                contentY = Math.max(0, Math.min(contentHeight - height, Math.min(top - 40, Math.max(contentY, top + item.height + 12 - height))));
            }

            Column {
                id: content
                width: pages.width

                Grid {
                    columns: sheet.columns
                    KItemModels.KSortFilterProxyModel {
                        id: byName
                        sourceModel: launcher.rootModel.modelForRow(sheet.group)
                        sortRoleName: "display"
                        sortCaseSensitivity: Qt.CaseInsensitive
                    }
                    Repeater {
                        model: byName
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
                Column {
                    width: parent.width
                    visible: files.count > 0 && sheet.group === 0
                    Heading { text: i18n("Recent"); ruled: true }
                    Row {
                        x: 14
                        spacing: 24
                        Repeater {
                            id: files
                            model: launcher.files
                            delegate: RecentFile {
                                visible: index < 3
                                width: (content.width - 28 - 24 * 2) / 3
                            }
                        }
                    }
                }
            }
        }

        Row {
            id: power
            // On the side of the bar, away from the cut corner
            x: sheet.mirrored ? parent.width - width - sheet.margin + 14 : sheet.margin - 14
            anchors { bottom: parent.bottom; bottomMargin: sheet.height > 900 ? 34 : 14 }
            layoutDirection: Qt.LeftToRight
            PowerButton { line: "lock"; text: i18n("Lock"); visible: session.canLock; onClicked: act(() => session.lock()) }
            PowerButton { line: "logout"; text: i18n("Log out"); visible: session.canLogout; onClicked: act(() => session.requestLogout()) }
            PowerButton { line: "moon"; text: i18n("Sleep"); visible: session.canSuspend; onClicked: act(() => session.suspend()) }
            PowerButton { line: "refresh"; text: i18n("Restart"); visible: session.canReboot; onClicked: act(() => session.requestReboot()) }
            PowerButton { line: "power"; text: i18n("Shut down"); visible: session.canShutdown; onClicked: act(() => session.requestShutdown()) }
        }
    }

    component Heading: Item {
        property alias text: words.text
        property bool ruled
        width: parent.width
        height: words.height + (ruled ? 62 : 12)
        Rectangle {
            visible: parent.ruled
            x: 14
            y: 18
            width: parent.width - 28
            height: 1
            color: sheet.line
        }
        Text {
            id: words
            x: 14
            y: parent.ruled ? 50 : 0
            color: Kirigami.Theme.highlightColor
            textFormat: Text.PlainText
            renderType: Text.NativeRendering
            font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 1.16; weight: Font.Medium }
        }
    }

    component PowerButton: PC3.AbstractButton {
        id: button
        property string line
        function act(action) {
            launcher.close();
            action();
        }
        padding: 14
        topPadding: 10
        bottomPadding: 10
        hoverEnabled: true
        contentItem: Row {
            spacing: 10
            Valcon.LineIcon {
                anchors.verticalCenter: parent.verticalCenter
                width: 20
                height: 20
                line: button.line
                color: label.color
            }
            Text {
                id: label
                anchors.verticalCenter: parent.verticalCenter
                text: button.text
                color: Qt.alpha(Kirigami.Theme.textColor, button.hovered || button.visualFocus ? 1 : 0.8)
                renderType: Text.NativeRendering
                font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 1.02 }
            }
        }
        background: Rectangle {
            color: Qt.alpha(Kirigami.Theme.textColor, button.hovered || button.visualFocus ? 0.08 : 0)
        }
    }
}
