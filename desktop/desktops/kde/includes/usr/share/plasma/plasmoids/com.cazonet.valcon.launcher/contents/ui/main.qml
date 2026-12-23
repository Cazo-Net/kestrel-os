// Valcon launcher: the falcon at the start of the bar. It opens a sheet beside the bar with a
// search, the applications in groups, the last files and the power row. The models for
// applications, files and search are Plasma's own.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.private.kicker as Kicker
import com.cazonet.valcon as Valcon
import com.cazonet.valcon.system as System

PlasmoidItem {
    id: launcher

    property string query
    readonly property alias rootModel: rootModel
    readonly property alias runnerModel: runnerModel
    readonly property alias files: files
    readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical
    readonly property rect screen: Plasmoid.containment.screenGeometry

    function open() {
        content.active = true;
        window.visible = true;
        window.requestActivate();
    }
    function close() {
        window.visible = false;
    }

    Kicker.RootModel {
        id: rootModel
        autoPopulate: false
        appletInterface: launcher
        appNameFormat: 0
        flat: true
        sorted: false     // the groups keep the order of the menu file
        showSeparators: false
        showTopLevelItems: true
        showAllApps: true
        showAllAppsCategorized: false
        showRecentApps: false
        showRecentDocs: false
        showPowerSession: false
        showFavoritesPlaceholder: false
        Component.onCompleted: refresh()
    }
    Kicker.RunnerModel {
        id: runnerModel
        appletInterface: launcher
        mergeResults: true
        query: launcher.query
        onRequestUpdateQuery: text => launcher.query = text
    }
    Kicker.RecentUsageModel {
        id: files
        shownItems: Kicker.RecentUsageModel.OnlyDocs
        ordering: Kicker.RecentUsageModel.Recent
    }
    Kicker.ProcessRunner {
        id: processRunner
    }

    Recolor {}

    // A hidden bar comes out while the sheet is open, also when the Windows key opened it.
    Plasmoid.status: window.visible ? PlasmaCore.Types.NeedsAttentionStatus : PlasmaCore.Types.PassiveStatus
    Plasmoid.icon: "valcon"
    Plasmoid.constraintHints: Plasmoid.CanFillArea
    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: i18n("Edit the applications…")
            icon.name: "kmenuedit"
            visible: Plasmoid.immutability !== PlasmaCore.Types.SystemImmutable
            onTriggered: processRunner.runMenuEditor()
        }
    ]
    Connections {
        target: Plasmoid
        function onActivated() {     // the Windows key
            window.visible ? launcher.close() : launcher.open();
        }
    }

    preferredRepresentation: fullRepresentation
    fullRepresentation: MouseArea {
        id: compact
        property bool wasOpen

        // The home screen marks the place where the bar hides.
        Binding {
            target: System.Shell
            property: "hiddenBar"
            value: compact.Window.window?.visibilityMode ? Plasmoid.location : 0     // 0: always visible
        }
        Binding {
            target: System.Shell
            property: "barScreen"
            value: Plasmoid.containment.screen
        }

        Layout.minimumHeight: launcher.vertical ? 76 : -1
        Layout.maximumHeight: launcher.vertical ? 76 : Infinity
        Layout.minimumWidth: launcher.vertical ? -1 : 76
        Layout.maximumWidth: launcher.vertical ? Infinity : 76
        hoverEnabled: true
        activeFocusOnTab: true
        Accessible.name: Plasmoid.title
        Accessible.role: Accessible.Button
        Keys.onReturnPressed: launcher.open()
        // The press itself takes the focus from an open sheet and closes it.
        onPressed: wasOpen = window.visible || window.closedAt > Date.now() - 200
        onClicked: if (!wasOpen) launcher.open()
        Component.onCompleted: window.visualParent = compact

        // As easy to find as the start button of other systems: a lit tile with the falcon
        Valcon.Card {
            anchors { fill: parent; margins: 7 }
            radius: 11
            cut: 16
            warm: compact.containsMouse || compact.activeFocus || window.visible ? 0.36 : 0.2
        }
        Valcon.LineIcon {
            anchors.centerIn: parent
            width: 46
            height: 46
            line: "falcon"
            color: Kirigami.Theme.highlightColor
        }
        PlasmaCore.ToolTipArea {
            anchors.fill: parent
            mainText: i18n("All apps")
            subText: i18n("Also opens with the Windows key")
        }
    }

    PlasmaCore.Dialog {
        id: window
        property double closedAt
        flags: Qt.WindowStaysOnTopHint
        location: Plasmoid.location
        backgroundHints: PlasmaCore.Dialog.NoBackground
        hideOnWindowDeactivate: true
        onVisibleChanged: {
            if (visible) {
                content.item.appear();
            } else {
                closedAt = Date.now();
                launcher.query = "";
            }
        }
        mainItem: Loader {
            id: content
            active: false
            width: Math.min(1180, launcher.screen.width - (launcher.vertical ? 84 : 0))
            height: launcher.screen.height - (launcher.vertical ? 0 : launcher.height)
            sourceComponent: Sheet {}
        }
    }
    // The sheet is ready before it is needed, but it does not hold up the start of the desktop.
    Timer {
        interval: 5000
        running: !content.active
        onTriggered: {
            content.active = true;
            // A bar without the open apps is from before the side bar.
            if (!Plasmoid.containment.applets.some(a => a.pluginName === "com.cazonet.valcon.tasks")) System.Shell.renew();
        }
    }
}
