import QtQuick
import QtQuick.Layouts
import org.kde.coreaddons as KCoreAddons
import org.kde.kirigami as Kirigami
import org.kde.kirigamiaddons.components as KirigamiComponents
import org.kde.plasma.components as PC3
import org.kde.plasma.extras as PlasmaExtras
import org.kde.plasma.plasmoid
import org.kde.plasma.private.sessions as Sessions

FocusScope {
    id: menu

    readonly property bool searching: launcher.query.trim().length > 0
    // -1 is the pinned applications; other values are rows of the application model.
    property int section: -1
    readonly property var results: launcher.runnerModel.count > 0 ? launcher.runnerModel.modelForRow(0) : null
    property bool searched // all results for the current text are there
    property bool pointing // the pointer moved since the last key: only then it selects what is under it

    Layout.minimumWidth: Kirigami.Units.gridUnit * 38
    Layout.minimumHeight: Kirigami.Units.gridUnit * 28
    Layout.preferredWidth: Kirigami.Units.gridUnit * 42
    Layout.preferredHeight: Kirigami.Units.gridUnit * 31

    function reset() {
        launcher.query = "";
        section = -1;
        grid.currentIndex = 0;
        pointer.known = pointing = false;
        search.forceActiveFocus();
    }

    function start(view) {
        if (view.model && view.count > 0) {
            view.model.trigger(Math.max(view.currentIndex, 0), "", null);
            launcher.expanded = false;
        }
    }

    // Enter can come before the search is done. The best result then starts once it is known.
    function accept(view) {
        if (view === list && !searched && !list.chosen) {
            early.restart();
        } else {
            start(view);
        }
    }

    Timer {
        id: early
        interval: 500
        onTriggered: menu.start(list)
    }

    Connections {
        target: launcher.runnerModel
        function onQueryChanged() {
            early.stop();
            menu.searched = menu.pointing = list.chosen = false;
            list.selectBest();
        }
        function onQueryFinished() {
            menu.searched = true;
            if (early.running) {
                early.stop();
                menu.start(list);
            }
        }
    }

    HoverHandler {
        id: pointer
        property bool known
        property point last
        onPointChanged: {
            const at = point.scenePosition;
            if (known && (at.x !== last.x || at.y !== last.y)) {
                menu.pointing = true;
            }
            known = true;
            last = at;
        }
    }

    Connections {
        target: launcher
        function onExpandedChanged() {
            if (launcher.expanded) {
                menu.reset();
                appear.restart();
            }
        }
    }

    Sessions.SessionManagement { id: session }
    KCoreAddons.KUser { id: user }

    ParallelAnimation {
        id: appear
        NumberAnimation { target: content; property: "opacity"; from: 0; to: 1; duration: Kirigami.Units.longDuration; easing.type: Easing.OutCubic }
        NumberAnimation { target: content; property: "y"; from: -Kirigami.Units.gridUnit / 2; to: 0; duration: Kirigami.Units.longDuration; easing.type: Easing.OutCubic }
    }

    Keys.onEscapePressed: event => {
        if (searching) {
            launcher.query = "";
        } else {
            launcher.expanded = false;
        }
    }

    ColumnLayout {
        id: content
        width: parent.width
        height: parent.height
        spacing: Kirigami.Units.largeSpacing

        PC3.TextField {
            id: search
            Layout.fillWidth: true
            Layout.margins: Kirigami.Units.largeSpacing
            Layout.bottomMargin: 0
            focus: true
            leftPadding: Kirigami.Units.gridUnit * 2.2
            topPadding: Kirigami.Units.largeSpacing * 1.25
            bottomPadding: topPadding
            font.pointSize: Kirigami.Theme.defaultFont.pointSize * 1.15
            placeholderText: i18n("Search apps, files and settings")
            text: launcher.query
            onTextEdited: launcher.query = text
            Accessible.name: placeholderText

            Keys.onDownPressed: {
                menu.pointing = false;
                if (menu.searching) list.choose(list.currentIndex + 1); else grid.moveCurrentIndexDown();
            }
            Keys.onUpPressed: {
                menu.pointing = false;
                if (menu.searching) list.choose(list.currentIndex - 1); else grid.moveCurrentIndexUp();
            }
            Keys.onLeftPressed: event => {
                if (menu.searching) event.accepted = false; else grid.moveCurrentIndexLeft();
            }
            Keys.onRightPressed: event => {
                if (menu.searching) event.accepted = false; else grid.moveCurrentIndexRight();
            }
            onAccepted: menu.accept(menu.searching ? list : grid)

            background: Rectangle {
                radius: Kirigami.Units.largeSpacing * 1.25
                color: Qt.alpha(Kirigami.Theme.textColor, 0.06)
                border.width: 1
                border.color: search.activeFocus ? Qt.alpha(Kirigami.Theme.highlightColor, 0.75) : Qt.alpha(Kirigami.Theme.textColor, 0.15)
            }
            Kirigami.Icon {
                anchors { left: parent.left; leftMargin: Kirigami.Units.largeSpacing * 1.25; verticalCenter: parent.verticalCenter }
                width: Kirigami.Units.iconSizes.small
                height: width
                source: "search-symbolic"
                color: Kirigami.Theme.textColor
                isMask: true
                opacity: 0.7
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.leftMargin: Kirigami.Units.largeSpacing
            Layout.rightMargin: Kirigami.Units.largeSpacing
            spacing: Kirigami.Units.largeSpacing

            // Sections
            PC3.ScrollView {
                Layout.preferredWidth: Kirigami.Units.gridUnit * 10
                Layout.fillHeight: true
                visible: !menu.searching

                ListView {
                    id: sections
                    clip: true
                    model: launcher.rootModel
                    currentIndex: menu.section
                    highlightFollowsCurrentItem: false
                    boundsBehavior: Flickable.StopAtBounds
                    header: Section {
                        width: sections.width
                        text: i18n("Pinned")
                        icon.name: "window-pin"
                        current: menu.section === -1
                        onChosen: menu.section = -1
                    }
                    delegate: Section {
                        required property int index
                        required property var model
                        width: sections.width
                        text: model.display
                        icon.name: typeof model.decoration === "string" ? model.decoration : ""
                        current: menu.section === index
                        onChosen: menu.section = index
                    }
                }
            }

            Kirigami.Separator {
                Layout.fillHeight: true
                visible: !menu.searching
                opacity: 0.5
            }

            // Applications in the chosen section
            PC3.ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: !menu.searching

                GridView {
                    id: grid
                    clip: true
                    readonly property int columns: Math.max(1, Math.floor(width / (Kirigami.Units.gridUnit * 6.6)))
                    cellWidth: Math.floor(width / columns)
                    cellHeight: Kirigami.Units.gridUnit * 6.4
                    boundsBehavior: Flickable.StopAtBounds
                    model: menu.section < 0 ? launcher.rootModel.favoritesModel : launcher.rootModel.modelForRow(menu.section)
                    onModelChanged: currentIndex = 0
                    delegate: AppTile {
                        width: grid.cellWidth
                        height: grid.cellHeight
                    }
                    highlightMoveDuration: Kirigami.Units.shortDuration
                }
            }

            // Search results
            PC3.ScrollView {
                Layout.fillWidth: true
                Layout.fillHeight: true
                visible: menu.searching

                ListView {
                    id: list
                    clip: true
                    model: menu.searching ? menu.results : null
                    boundsBehavior: Flickable.StopAtBounds
                    delegate: ResultRow {
                        width: list.width
                        onPointedChanged: if (pointed) list.choose(index)
                    }

                    // Results arrive in several steps, and a better one can come later. The best one
                    // stays selected until the user chooses another.
                    property bool chosen
                    function choose(index) {
                        chosen = true;
                        currentIndex = Math.max(0, Math.min(index, count - 1));
                    }
                    function selectBest() {
                        if (!chosen) {
                            currentIndex = 0;
                        }
                    }
                    onCurrentIndexChanged: Qt.callLater(selectBest)
                    PlasmaExtras.PlaceholderMessage {
                        anchors.centerIn: parent
                        width: parent.width - Kirigami.Units.gridUnit * 4
                        visible: menu.searching && menu.searched && list.count === 0
                        iconName: "search-symbolic"
                        text: i18n("Nothing found")
                    }
                }
            }
        }

        // User and session
        Rectangle {
            Layout.fillWidth: true
            implicitHeight: footer.implicitHeight + Kirigami.Units.largeSpacing * 1.5
            color: Qt.alpha(Kirigami.Theme.textColor, 0.045)
            radius: Kirigami.Units.largeSpacing * 1.25

            RowLayout {
                id: footer
                anchors { fill: parent; leftMargin: Kirigami.Units.largeSpacing; rightMargin: Kirigami.Units.largeSpacing }
                spacing: Kirigami.Units.smallSpacing

                KirigamiComponents.Avatar {
                    implicitWidth: Kirigami.Units.iconSizes.medium
                    implicitHeight: implicitWidth
                    source: user.faceIconUrl
                    name: user.fullName || user.loginName
                    color: Kirigami.Theme.highlightColor
                }
                PC3.Label {
                    Layout.fillWidth: true
                    Layout.leftMargin: Kirigami.Units.smallSpacing
                    text: user.fullName || user.loginName
                    font.weight: Font.Medium
                    elide: Text.ElideRight
                }
                SessionButton { icon.name: "system-lock-screen-symbolic"; text: i18n("Lock"); visible: session.canLock; onClicked: act(() => session.lock()) }
                SessionButton { icon.name: "system-log-out-symbolic"; text: i18n("Log out"); visible: session.canLogout; onClicked: act(() => session.requestLogout()) }
                SessionButton { icon.name: "system-reboot-symbolic"; text: i18n("Restart"); visible: session.canReboot; onClicked: act(() => session.requestReboot()) }
                SessionButton { icon.name: "system-shutdown-symbolic"; text: i18n("Shut down"); visible: session.canShutdown; onClicked: act(() => session.requestShutdown()) }
            }
        }
    }

    component SessionButton: PC3.ToolButton {
        display: PC3.AbstractButton.IconOnly
        PC3.ToolTip.text: text
        PC3.ToolTip.visible: hovered
        PC3.ToolTip.delay: Kirigami.Units.toolTipDelay
        function act(action) {
            launcher.expanded = false;
            action();
        }
    }
}
