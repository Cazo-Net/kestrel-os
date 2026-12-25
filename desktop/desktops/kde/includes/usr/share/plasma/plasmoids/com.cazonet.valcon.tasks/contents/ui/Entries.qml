import QtQuick
import QtQuick.Layouts
import org.kde.kirigami as Kirigami
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.plasmoid
import org.kde.taskmanager as TaskManager
import com.cazonet.valcon as Valcon
import com.cazonet.valcon.system as System

ListView {
    id: entries

    readonly property bool vertical: Plasmoid.formFactor === PlasmaCore.Types.Vertical
    readonly property int edge: Plasmoid.location === PlasmaCore.Types.RightEdge ? Qt.RightEdge
                              : Plasmoid.location === PlasmaCore.Types.BottomEdge ? Qt.BottomEdge
                              : Plasmoid.location === PlasmaCore.Types.TopEdge ? Qt.TopEdge : Qt.LeftEdge
    readonly property int extent: vertical ? height : width
    readonly property int full: Math.min(56, vertical ? width : height)
    readonly property int least: 40
    // Until the next piece of the bar, without the end of this one
    readonly property int most: Math.max(3 * (least + spacing), room.space - 20)
    // Entries get smaller when there are many, and below a point the list scrolls. Then only whole ones show.
    readonly property int shown: Math.max(1, Math.min(count, Math.floor((extent + spacing) / (least + spacing))))
    readonly property int step: Math.max(least, Math.min(full, Math.floor((extent + spacing) / shown) - spacing))

    Layout.minimumHeight: vertical ? Math.min(3 * (least + spacing), Layout.preferredHeight) : -1
    Layout.preferredHeight: vertical ? Math.min(most, Math.max(1, count) * (full + spacing) - spacing) : -1
    Layout.maximumHeight: Layout.preferredHeight
    Layout.fillHeight: vertical
    Layout.minimumWidth: vertical ? -1 : Math.min(3 * (least + spacing), Layout.preferredWidth)
    Layout.preferredWidth: vertical ? -1 : Math.min(most, Math.max(1, count) * (full + spacing) - spacing)
    Layout.maximumWidth: Layout.preferredWidth
    Layout.fillWidth: !vertical

    orientation: vertical ? ListView.Vertical : ListView.Horizontal
    spacing: 2
    clip: true
    interactive: vertical ? contentHeight > height : contentWidth > width
    boundsBehavior: Flickable.StopAtBounds
    snapMode: ListView.SnapToItem
    keyNavigationEnabled: true
    // The wheel moves a list that is too long, also in a bar at the bottom, and the open window's entry is always in it.
    WheelHandler {
        parent: entries
        enabled: entries.interactive
        acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad
        onWheel: wheel => {
            const by = (wheel.angleDelta.y || wheel.angleDelta.x) / 120 * (entries.step + entries.spacing);
            if (entries.vertical) {
                entries.contentY = Math.max(entries.originY, Math.min(entries.originY + entries.contentHeight - entries.height, entries.contentY - by));
            } else {
                entries.contentX = Math.max(entries.originX, Math.min(entries.originX + entries.contentWidth - entries.width, entries.contentX - by));
            }
        }
    }
    // With a first entry chosen, Qt keeps drawing the entry of a window that was open when the bar
    // started, also after that window is closed.
    currentIndex: -1

    // Meta and a number. Plasma looks for this function here.
    function activateTaskAtIndex(index) {
        if (typeof index === "number") {
            tasks.requestActivate(tasks.makeModelIndex(index));
        }
    }

    System.Room { id: room; parent: entries; gap: 12 }      // as in plasma-style/generate.py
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
        onActiveTaskChanged: if (activeTask.valid) entries.positionViewAtIndex(activeTask.row, ListView.Contain)
        onLauncherListChanged: Plasmoid.configuration.launchers = launcherList
        Component.onCompleted: {
            launcherList = Plasmoid.configuration.launchers;
            System.Shell.kept = Plasmoid.configuration;     // the Start menu keeps applications here
        }
    }
    Connections {
        target: Plasmoid.configuration
        function onLaunchersChanged() {
            tasks.launcherList = Plasmoid.configuration.launchers;
        }
    }
    // The hidden bar comes out when a window wants attention, and with its other pieces.
    Binding {
        target: Plasmoid
        property: "status"
        value: tasks.anyTaskDemandsAttention || room.called ? PlasmaCore.Types.NeedsAttentionStatus : PlasmaCore.Types.PassiveStatus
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
        name: model.AppName || model.display
        picture: model.decoration
        active: model.IsActive
        open: !model.IsLauncher
        calling: model.IsDemandingAttention
        opacity: model.IsStartup ? 0.6 : 1
        // KWin wants to know where a window goes when it is minimized.
        function publish() {
            if (open && tasks) {   // an entry can be gone when its turn comes
                tasks.requestPublishDelegateGeometry(place, Qt.rect(Kirigami.ScenePosition.x, Kirigami.ScenePosition.y, width, height), entry);
            }
        }
        readonly property string where: `${open} ${index} ${Kirigami.ScenePosition.x} ${Kirigami.ScenePosition.y} ${width} ${model.ChildCount}`
        onWhereChanged: Qt.callLater(publish)
        // Its icon hops beside the pointer meanwhile, see the KWin script valcon-opening.
        readonly property bool opening: model.IsStartup === true
        onOpeningChanged: System.Shell.tellOpening(opening ? model.decoration : undefined)
        Component.onCompleted: if (opening) System.Shell.tellOpening(model.decoration)
        Component.onDestruction: if (opening) System.Shell.tellOpening(undefined)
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

        // Its menus keep the same distance from the bar as everything else that opens there.
        readonly property alias away: around
        Item {
            id: around
            anchors { fill: parent; leftMargin: entries.vertical ? -10 : 0; rightMargin: anchors.leftMargin; topMargin: entries.vertical ? 0 : -10; bottomMargin: anchors.topMargin }
        }
        PlasmaCore.ToolTipArea {
            anchors.fill: parent
            location: Plasmoid.location
            mainText: entry.name
            subText: !entry.open ? "" : entry.model.IsGroupParent ? i18np("%1 window", "%1 windows", entry.model.ChildCount) : entry.model.display === entry.name ? "" : entry.model.display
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
