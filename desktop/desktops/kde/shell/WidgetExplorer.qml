import QtQuick
import QtQuick.Controls as QQC2
import org.kde.kirigami as Kirigami
import org.kde.kwindowsystem
import org.kde.plasma.components as PC3
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.extras as PlasmaExtras
import org.kde.plasma.private.shell
import com.cazonet.valcon as Valcon

// The list of widgets that can be put on the desktop or in the bar: one line for each, a click
// adds it, and it can be dragged to its place. It stands in for Plasma's own panel, which is three
// times as large, so Plasma sets and reads some of these properties.
FocusScope {
    id: main

    property QtObject containment
    property PlasmaCore.Dialog sidePanel
    property bool dragging
    readonly property bool preventWindowHide: dragging || kinds.status !== PlasmaExtras.Menu.Closed || more.status !== PlasmaExtras.Menu.Closed
    readonly property bool outputOnly: dragging
    readonly property WidgetExplorer explorer: root.widgetExplorer
    readonly property real size: Kirigami.Theme.defaultFont.pointSize

    signal closed()

    function add(row) {
        if (row?.model.isSupported) {
            explorer.addApplet(row.model.pluginName);
        }
    }

    width: 340
    opacity: dragging ? 0.3 : 1

    onPreventWindowHideChanged: if (!preventWindowHide && !sidePanel.active) sidePanel.requestActivate()
    onVisibleChanged: if (!visible) KWindowSystem.showingDesktop = false
    onClosed: {
        // Opened from the bar's settings: go back to them
        const bar = explorer?.containment;
        if (bar && bar.containmentType === 1 && !bar.userConfiguring) {
            bar.internalAction("configure").trigger();
        }
    }
    Component.onCompleted: {
        if (!root.widgetExplorer) {
            root.widgetExplorer = made.createObject(root);
        }
        root.widgetExplorer.containment = main.containment;
        list.model = explorer.widgetsModel;
        search.forceActiveFocus();
    }
    Component.onDestruction: {
        if (pendingUninstallTimer.running) {
            explorer.widgetsModel.filterQuery = explorer.widgetsModel.filterType = explorer.widgetsModel.searchTerm = "";
        } else {
            root.widgetExplorer.destroy();
            root.widgetExplorer = null;
        }
    }
    Keys.onEscapePressed: search.text.length ? search.clear() : main.closed()
    Keys.onReturnPressed: main.add(list.currentItem)
    Keys.onEnterPressed: main.add(list.currentItem)

    Component {
        id: made
        WidgetExplorer { onShouldClose: main.closed() }
    }
    PlasmaExtras.ModelContextMenu {
        id: kinds
        visualParent: kind
        onClicked: model => {
            kind.chosen = model.filterData ? model.display : "";
            main.explorer.widgetsModel.filterQuery = model.filterData;
            main.explorer.widgetsModel.filterType = model.filterType;
            list.positionViewAtBeginning();
        }
    }
    PlasmaExtras.ModelContextMenu {
        id: more
        visualParent: get
        onClicked: model => model.trigger()
    }

    component Mark: PC3.ToolButton {
        property alias line: drawing.line
        property alias tone: drawing.color
        implicitWidth: 34
        implicitHeight: 34
        display: PC3.AbstractButton.IconOnly
        Accessible.name: text
        contentItem: Item {
            Valcon.LineIcon { id: drawing; anchors.centerIn: parent; width: 20; height: 20 }
        }
        PC3.ToolTip { text: parent.text }
    }

    Item {
        id: head
        width: parent.width
        height: 96

        Kirigami.Heading {
            anchors { left: parent.left; leftMargin: 14; verticalCenter: close.verticalCenter }
            text: i18nd("plasma_shell_org.kde.plasma.desktop", "Widgets")
            textFormat: Text.PlainText
            level: 3
        }
        Mark {
            id: kind
            property string chosen
            anchors { right: get.left; verticalCenter: close.verticalCenter }
            line: "list-details"
            tone: chosen.length ? Kirigami.Theme.highlightColor : Kirigami.Theme.textColor
            text: chosen || i18nd("plasma_shell_org.kde.plasma.desktop", "Categories")
            onClicked: {
                kinds.model = main.explorer.filterModel;
                kinds.open(0, height);
            }
        }
        Mark {
            id: get
            anchors { right: close.left; verticalCenter: close.verticalCenter }
            line: "download"
            text: i18ndc("plasma_shell_org.kde.plasma.desktop", "@action:button", "Get New Widgets…")
            onClicked: {
                more.model = main.explorer.widgetsMenuActions;
                more.open(0, height);
            }
        }
        Mark {
            id: close
            anchors { right: parent.right; rightMargin: 6; top: parent.top; topMargin: 6 }
            line: "x"
            text: i18nd("plasma_shell_org.kde.plasma.desktop", "Close")
            onClicked: main.closed()
        }
        PC3.TextField {
            id: search
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; leftMargin: 14; rightMargin: 14; bottomMargin: 8 }
            height: 38
            focus: true
            leftPadding: 30
            placeholderText: i18nd("plasma_shell_org.kde.plasma.desktop", "Search…")
            onTextChanged: {
                main.explorer.widgetsModel.searchTerm = text;
                list.currentIndex = text.length ? 0 : -1;
                list.positionViewAtBeginning();
            }
            Keys.onDownPressed: list.incrementCurrentIndex()
            Keys.onUpPressed: list.decrementCurrentIndex()
            background: Item {
                Valcon.LineIcon { anchors.verticalCenter: parent.verticalCenter; width: 20; height: 20; line: "search"; color: Kirigami.Theme.highlightColor }
                Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Kirigami.Theme.highlightColor }
            }
        }
    }

    PC3.ScrollView {
        anchors { left: parent.left; right: parent.right; top: head.bottom; bottom: foot.top }
        PC3.ScrollBar.horizontal.policy: PC3.ScrollBar.AlwaysOff

        ListView {
            id: list
            currentIndex: -1
            highlightMoveDuration: 0
            reuseItems: true
            highlight: Rectangle {
                color: Qt.alpha(Kirigami.Theme.textColor, 0.07)
                Rectangle { width: 3; height: parent.height; color: Kirigami.Theme.highlightColor }
            }
            delegate: Item {
                id: row
                required property int index
                required property var model
                readonly property bool leaving: pendingUninstallTimer.applets.includes(model.pluginName)
                readonly property bool current: ListView.isCurrentItem
                width: ListView.view.width
                height: 50
                opacity: model.isSupported && !leaving ? 1 : 0.5
                Accessible.role: Accessible.ListItem
                Accessible.name: model.name
                Accessible.description: model.description

                HoverHandler { onHoveredChanged: if (hovered) list.currentIndex = row.index }
                TapHandler { enabled: !row.leaving; onTapped: main.add(row) }

                Drag.dragType: Drag.Automatic
                Drag.supportedActions: Qt.MoveAction | Qt.LinkAction
                Drag.mimeData: ({ "text/x-plasmoidservicename": model.pluginName })
                Drag.onDragStarted: {
                    KWindowSystem.showingDesktop = true;
                    main.dragging = true;
                }
                Drag.onDragFinished: main.dragging = false
                DragHandler {
                    id: drag
                    target: null
                    enabled: row.model.isSupported && !row.leaving
                    onActiveChanged: {
                        if (!active) {
                            row.Drag.active = false;
                            return;
                        }
                        picture.grabToImage(result => {
                            if (drag.active) {
                                row.Drag.imageSource = result.url;
                                row.Drag.active = true;
                            }
                        }, Qt.size(48, 48));
                    }
                }

                Kirigami.Icon {
                    id: picture
                    anchors { left: parent.left; leftMargin: 14; verticalCenter: parent.verticalCenter }
                    width: 26
                    height: 26
                    source: row.model.decoration
                    animated: false
                }
                Column {
                    anchors { left: picture.right; leftMargin: 12; right: marks.left; rightMargin: 6; verticalCenter: parent.verticalCenter }
                    PC3.Label {
                        width: parent.width
                        text: row.model.name
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                    }
                    PC3.Label {
                        width: parent.width
                        text: row.model.isSupported ? row.model.description : row.model.unsupportedMessage
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        color: Kirigami.Theme.disabledTextColor
                        font.pointSize: main.size * 0.85
                    }
                }
                Row {
                    id: marks
                    anchors { right: parent.right; rightMargin: 12; verticalCenter: parent.verticalCenter }
                    PC3.Label {
                        anchors.verticalCenter: parent.verticalCenter
                        visible: row.model.running > 0
                        text: row.model.running
                        color: Kirigami.Theme.highlightColor
                    }
                    Mark {
                        visible: row.current && row.model.running > 0
                        line: "minus"
                        text: i18nd("plasma_shell_org.kde.plasma.desktop", "Remove all instances")
                        onClicked: main.explorer.removeAllInstances(row.model.pluginName)
                    }
                    Mark {
                        visible: row.current && row.model.local
                        line: row.leaving ? "refresh" : "trash"
                        text: row.leaving ? i18nd("plasma_shell_org.kde.plasma.desktop", "Undo uninstall")
                                          : i18ndc("plasma_shell_org.kde.plasma.desktop", "@info:tooltip uninstall a widget", "Uninstall")
                        onClicked: {
                            const name = row.model.pluginName, pending = pendingUninstallTimer.applets;
                            pendingUninstallTimer.applets = row.leaving ? pending.filter(other => other !== name) : [...pending, name];
                            pendingUninstallTimer.applets.length ? pendingUninstallTimer.restart() : pendingUninstallTimer.stop();
                        }
                    }
                }
            }
        }
    }
    PC3.Label {
        anchors { centerIn: parent }
        visible: list.count === 0
        width: parent.width - 60
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.WordWrap
        color: Kirigami.Theme.disabledTextColor
        text: i18nd("plasma_shell_org.kde.plasma.desktop", "No widgets matched the search terms")
    }

    Item {
        id: foot
        anchors { left: parent.left; right: parent.right; bottom: parent.bottom }
        height: 44
        Rectangle { width: parent.width; height: 1; color: Kirigami.ColorUtils.linearInterpolation(Kirigami.Theme.backgroundColor, Kirigami.Theme.textColor, 0.12) }
        PC3.Label {
            anchors.centerIn: parent
            visible: pendingUninstallTimer.applets.length === 0
            text: i18n("Click to add, or drag it to its place")
            color: Kirigami.Theme.disabledTextColor
            font.pointSize: main.size * 0.85
        }
        PC3.Button {
            anchors.centerIn: parent
            visible: pendingUninstallTimer.applets.length > 0
            text: i18ndcp("plasma_shell_org.kde.plasma.desktop", "@action:button uninstall widgets in widget explorer", "Confirm Removal of One Widget", "Confirm Removal of %1 Widgets", pendingUninstallTimer.applets.length)
            onClicked: pendingUninstallTimer.uninstall()
        }
    }
}
