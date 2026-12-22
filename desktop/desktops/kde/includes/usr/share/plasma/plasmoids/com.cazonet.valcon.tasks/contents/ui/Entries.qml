import QtQuick
import QtQuick.Layouts
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.plasma.private.showdesktop
import org.kde.taskmanager as TaskManager
import com.cazonet.valcon as Valcon

ListView {
    id: entries

    readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical
    readonly property int edge: Plasmoid.location === PlasmaCore.Types.RightEdge ? Qt.RightEdge
                              : Plasmoid.location === PlasmaCore.Types.BottomEdge ? Qt.BottomEdge
                              : Plasmoid.location === PlasmaCore.Types.TopEdge ? Qt.TopEdge : Qt.LeftEdge
    readonly property int extent: vertical ? height : width
    readonly property int full: vertical ? 64 : 84
    readonly property int least: 40
    // Entries get smaller when there are many, and below a point the list scrolls.
    readonly property int step: Math.max(least, Math.min(full, Math.floor((extent + spacing) / (count + 1)) - spacing))

    Layout.minimumHeight: vertical ? 4 * (least + spacing) : -1
    Layout.preferredHeight: vertical ? (count + 1) * (full + spacing) - spacing : -1
    Layout.maximumHeight: Layout.preferredHeight
    Layout.fillHeight: vertical
    Layout.minimumWidth: vertical ? -1 : 4 * (least + spacing)
    Layout.preferredWidth: vertical ? -1 : (count + 1) * (full + spacing) - spacing
    Layout.maximumWidth: Layout.preferredWidth
    Layout.fillWidth: !vertical

    orientation: vertical ? ListView.Vertical : ListView.Horizontal
    spacing: 4
    clip: true
    interactive: vertical ? contentHeight > height : contentWidth > width
    boundsBehavior: Flickable.StopAtBounds
    keyNavigationEnabled: true
    // With a first entry chosen, Qt keeps drawing the entry of a window that was open when the bar
    // started, also after that window is closed.
    currentIndex: -1

    // Meta and a number. Plasma looks for this function here.
    function activateTaskAtIndex(index) {
        if (typeof index === "number") {
            tasks.requestActivate(tasks.makeModelIndex(index));
        }
    }

    ShowDesktop { id: desktop }
    TaskManager.VirtualDesktopInfo { id: desks }
    TaskManager.ActivityInfo { id: activities }
    Actions { id: actions }

    TaskManager.TasksModel {
        id: tasks
        activity: activities.currentActivity
        virtualDesktop: desks.currentDesktop
        filterByActivity: true
        groupMode: TaskManager.TasksModel.GroupApplications
        groupingWindowTasksThreshold: -1
        sortMode: TaskManager.TasksModel.SortManual
        launchInPlace: true
        separateLaunchers: true
        hideActivatedLaunchers: true
        onLauncherListChanged: Plasmoid.configuration.launchers = launcherList
        Component.onCompleted: launcherList = Plasmoid.configuration.launchers
    }
    Connections {
        target: Plasmoid.configuration
        function onLaunchersChanged() {
            tasks.launcherList = Plasmoid.configuration.launchers;
        }
    }
    // The hidden bar comes out when a window wants attention.
    Binding {
        target: Plasmoid
        property: "status"
        value: tasks.anyTaskDemandsAttention ? PlasmaCore.Types.NeedsAttentionStatus : PlasmaCore.Types.PassiveStatus
    }

    header: Item {
        width: entries.vertical ? entries.width : entries.step + entries.spacing
        height: entries.vertical ? entries.step + entries.spacing : entries.height
        Valcon.BarEntry {
            width: entries.vertical ? parent.width : entries.step
            height: entries.vertical ? entries.step : parent.height
            edge: entries.edge
            name: i18n("Home")
            line: "home"
            active: !tasks.activeTask.valid || desktop.showingDesktop
            onChosen: desktop.toggleDesktop()
        }
    }

    model: tasks
    delegate: Valcon.BarEntry {
        id: entry
        required property int index
        required property var model
        readonly property string app: model.AppId ?? ""
        readonly property var place: tasks.makeModelIndex(index)

        width: entries.vertical ? entries.width : entries.step
        height: entries.vertical ? entries.step : entries.height
        edge: entries.edge
        name: Valcon.Apps.name(app, model.AppName || model.display)
        line: Valcon.Apps.line(app)
        picture: model.decoration
        active: model.IsActive && !desktop.showingDesktop
        open: !model.IsLauncher
        calling: model.IsDemandingAttention
        opacity: model.IsStartup ? 0.6 : 1
        Accessible.description: model.IsLauncher ? "" : model.display

        onChosen: {
            if (model.IsGroupParent) {
                actions.windows(entry);
            } else if (model.IsActive) {
                tasks.requestToggleMinimized(place);
            } else {
                tasks.requestActivate(place);
            }
        }
        onAnother: tasks.requestNewInstance(place)
        onMenuAsked: actions.all(entry)

        PlasmaCore.ToolTipArea {
            anchors.fill: parent
            location: Plasmoid.location
            active: entry.open
            mainText: entry.name
            subText: entry.model.IsGroupParent ? i18np("%1 window", "%1 windows", entry.model.ChildCount) : entry.model.display
            textFormat: Text.PlainText
        }

        // Dragging an entry changes its place.
        drag.axis: Drag.None
        onPositionChanged: mouse => {
            if (!(pressedButtons & Qt.LeftButton)) {
                return;
            }
            const at = mapToItem(entries.contentItem, mouse.x, mouse.y);
            const other = entries.indexAt(at.x, at.y);
            if (other >= 0 && other !== index) {
                moved = true;
                tasks.move(index, other);
            }
        }
        property bool moved
        onReleased: {
            if (moved) {
                moved = false;
                tasks.syncLaunchers();
            }
        }
    }
    move: Transition { NumberAnimation { properties: "x,y"; duration: 120; easing.type: Easing.OutCubic } }
    displaced: move
}
