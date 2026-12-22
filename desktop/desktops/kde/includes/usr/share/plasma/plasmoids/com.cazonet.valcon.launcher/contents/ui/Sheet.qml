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
    readonly property int columns: width > 900 ? 3 : 2
    readonly property color line: Kirigami.ColorUtils.linearInterpolation(Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, 0.14)
    readonly property bool mirrored: Plasmoid.location === PlasmaCore.Types.RightEdge
    property Item current      // the entry that Enter starts
    property bool pointing     // the pointer moved since the last key: only then it selects

    function appear() {
        pages.contentY = 0;
        pointing = pointer.known = false;
        current = null;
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
                const ahead = from ? (at.x - from.x) * dx + (at.y - from.y) * dy : at.y * 4 + at.x;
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
            height: 72
            focus: true
            leftPadding: 50
            rightPadding: 0
            font { pointSize: sheet.size * 1.95; weight: Font.Light }
            placeholderText: i18n("Type to search everything")
            text: launcher.query
            onTextEdited: launcher.query = text
            Accessible.name: placeholderText
            Keys.onDownPressed: sheet.searching ? results.move(1) : sheet.move(0, 1)
            Keys.onUpPressed: sheet.searching ? results.move(-1) : sheet.move(0, -1)
            Keys.onLeftPressed: event => sheet.searching || !sheet.current ? event.accepted = false : sheet.move(-1, 0)
            Keys.onRightPressed: event => sheet.searching || !sheet.current ? event.accepted = false : sheet.move(1, 0)
            onAccepted: sheet.searching ? results.accept() : sheet.current?.start()
            background: Item {
                Valcon.LineIcon {
                    anchors.verticalCenter: parent.verticalCenter
                    width: 30
                    height: 30
                    line: "search"
                    color: Kirigami.Theme.highlightColor
                }
                Rectangle {
                    anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
                    height: 2
                    color: Kirigami.Theme.highlightColor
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
            anchors { top: search.bottom; topMargin: sheet.height > 900 ? 46 : 28; bottom: power.top; left: parent.left; right: parent.right; leftMargin: sheet.margin - 14; rightMargin: sheet.margin - 14 }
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

                // The first groups stand side by side, the others below them over the whole width.
                Row {
                    width: parent.width
                    Repeater {
                        model: Math.min(sheet.columns, launcher.rootModel.count)
                        delegate: Group {
                            required property int index
                            row: index
                            width: content.width / sheet.columns
                        }
                    }
                }
                Repeater {
                    model: Math.max(0, launcher.rootModel.count - sheet.columns)
                    delegate: Group {
                        required property int index
                        row: index + sheet.columns
                        width: content.width
                        wide: true
                    }
                }
                Column {
                    width: parent.width
                    visible: files.count > 0
                    Heading { text: i18n("Recent"); ruled: true }
                    Row {
                        x: 14
                        spacing: 24
                        Repeater {
                            id: files
                            model: launcher.files
                            delegate: RecentFile {
                                visible: index < sheet.columns
                                width: (content.width - 28 - 24 * (sheet.columns - 1)) / sheet.columns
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

    // One group of the application menu.
    component Group: Column {
        id: group
        property int row
        property bool wide
        readonly property var apps: launcher.rootModel.modelForRow(row)
        visible: entries.count > 0
        KItemModels.KSortFilterProxyModel {
            id: byName
            sourceModel: group.apps
            sortRoleName: "display"
            sortCaseSensitivity: Qt.CaseInsensitive
        }
        Heading {
            text: launcher.rootModel.data(launcher.rootModel.index(group.row, 0), Qt.DisplayRole) ?? ""
            ruled: group.wide
        }
        Grid {
            columns: group.wide ? sheet.columns : 1
            Repeater {
                id: entries
                model: byName
                delegate: AppRow {
                    width: group.wide ? group.width / sheet.columns - 8 : group.width - 8
                    onStarted: group.apps.trigger(byName.mapToSource(byName.index(index, 0)).row, "", null)
                }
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
