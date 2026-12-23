// Valcon launcher: the falcon and system name in the top bar, with a menu to search, pinned
// applications and categories. The application, search and favourites models are Plasma's own.
import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.components as PC3
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.private.kicker as Kicker

PlasmoidItem {
    id: launcher

    // The menu is made in advance, so that it opens at once, also the first time. It takes as long as
    // the rest of the bars, so it waits until they have been drawn and idle for a second.
    Connections {
        target: launcher.Window.window
        enabled: !launcher.preloadFullRepresentation
        function onFrameSwapped() { prepare.start(); }
    }
    Timer {
        id: prepare

        property double last: 0
        property int onTime: 0

        interval: 200
        repeat: true
        onTriggered: {
            const now = Date.now();
            onTime = now - last < 300 ? onTime + 1 : 0;   // late when the bars are at work
            last = now;
            if (onTime === 5) {
                stop();
                launcher.preloadFullRepresentation = true;
            }
        }
    }

    property string query
    readonly property alias rootModel: rootModel
    readonly property alias runnerModel: runnerModel

    Kicker.RootModel {
        id: rootModel
        autoPopulate: false
        appletInterface: launcher
        appNameFormat: 0
        flat: true
        sorted: true
        showSeparators: false
        showTopLevelItems: true
        showAllApps: true
        showAllAppsCategorized: false
        showRecentApps: false
        showRecentDocs: false
        showPowerSession: false
        showFavoritesPlaceholder: false

        Component.onCompleted: {
            favoritesModel.initForClient("com.cazonet.valcon.launcher.favorites.instance-" + Plasmoid.id);
            if (!Plasmoid.configuration.favoritesSaved) {
                if (favoritesModel.count < 1) {
                    favoritesModel.portOldFavorites(Plasmoid.configuration.favorites);
                }
                Plasmoid.configuration.favoritesSaved = true;
            }
            refresh();
        }
    }

    Kicker.RunnerModel {
        id: runnerModel
        appletInterface: launcher
        favoritesModel: rootModel.favoritesModel
        mergeResults: true
        query: launcher.query
        onRequestUpdateQuery: text => launcher.query = text
    }

    Kicker.ProcessRunner {
        id: processRunner
    }

    Recolor {}

    Plasmoid.icon: Plasmoid.configuration.icon
    Plasmoid.contextualActions: [
        PlasmaCore.Action {
            text: i18nd("plasma_applet_org.kde.plasma.kickoff", "Edit Applications…")
            icon.name: "kmenuedit"
            visible: Plasmoid.immutability !== PlasmaCore.Types.SystemImmutable
            onTriggered: processRunner.runMenuEditor()
        }
    ]
    Component.onCompleted: Plasmoid.activationTogglesExpanded = true

    preferredRepresentation: compactRepresentation

    compactRepresentation: MouseArea {
        id: compact
        property bool wasExpanded
        readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical

        Layout.minimumWidth: vertical ? 0 : row.implicitWidth + Kirigami.Units.largeSpacing * 2
        Layout.preferredWidth: Layout.minimumWidth
        Layout.minimumHeight: vertical ? width : 0
        hoverEnabled: true
        activeFocusOnTab: true
        Accessible.name: Plasmoid.title
        Accessible.role: Accessible.Button
        Keys.onReturnPressed: launcher.expanded = !launcher.expanded
        onPressed: wasExpanded = launcher.expanded
        onClicked: launcher.expanded = !wasExpanded

        RowLayout {
            id: row
            anchors.centerIn: parent
            spacing: Kirigami.Units.largeSpacing
            Kirigami.Icon {
                implicitWidth: Math.min(compact.vertical ? compact.width : compact.height, Kirigami.Units.iconSizes.medium)
                implicitHeight: implicitWidth
                source: Plasmoid.icon
                active: compact.containsMouse
                roundToIconSize: false
            }
            PC3.Label {
                visible: !compact.vertical && text.length > 0
                text: Plasmoid.configuration.menuLabel
                font.weight: Font.Medium
            }
        }
    }

    fullRepresentation: Menu {
        focus: true
    }
}
