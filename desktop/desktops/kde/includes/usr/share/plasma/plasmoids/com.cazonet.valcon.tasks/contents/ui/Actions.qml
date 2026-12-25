import QtQuick
import org.kde.plasma.core as PlasmaCore
import org.kde.plasma.extras as PlasmaExtras
import org.kde.plasma.plasmoid
import org.kde.plasma.private.taskmanager as TaskManagerApplet
import org.kde.taskmanager as TaskManager

// The menus of an entry in the dock: its windows, and everything else one can do with it.
Item {
    id: actions

    readonly property var roles: TaskManager.AbstractTasksModel

    TaskManagerApplet.Backend { id: backend }

    Component {
        id: menuComponent
        PlasmaExtras.Menu {
            placement: Plasmoid.location === PlasmaCore.Types.LeftEdge ? PlasmaExtras.Menu.RightPosedTopAlignedPopup
                     : Plasmoid.location === PlasmaCore.Types.RightEdge ? PlasmaExtras.Menu.LeftPosedTopAlignedPopup
                     : Plasmoid.location === PlasmaCore.Types.TopEdge ? PlasmaExtras.Menu.BottomPosedLeftAlignedPopup
                     : PlasmaExtras.Menu.TopPosedLeftAlignedPopup
            minimumWidth: 200
            onStatusChanged: {
                if (status === PlasmaExtras.Menu.Closed) {
                    Qt.callLater(destroy);
                }
            }
        }
    }
    Component { id: itemComponent; PlasmaExtras.MenuItem {} }
    Component { id: submenuComponent; PlasmaExtras.Menu {} }

    function add(menu, text, icon, action, more) {
        const item = itemComponent.createObject(menu, Object.assign({ text, icon }, more));
        if (action) {
            item.clicked.connect(action);
        }
        menu.addMenuItem(item);
        return item;
    }
    // A program chooses the title of its window, so a long one is cut and an & is just an &.
    function title(text) {
        text = String(text ?? "").replace(/\s+/g, " ").replace(/&/g, "&&");
        return text.length > 60 ? text.slice(0, 59) + "…" : text;
    }
    function addWindows(menu, entry) {
        for (let i = 0; i < entry.model.ChildCount; ++i) {
            const place = tasks.makeModelIndex(entry.index, i);
            add(menu, title(tasks.data(place, Qt.DisplayRole)), "", () => tasks.requestActivate(place), {
                checkable: true, checked: tasks.data(place, roles.IsActive),
            });
        }
    }

    function windows(entry) {
        const menu = menuComponent.createObject(actions, { visualParent: entry.away });
        addWindows(menu, entry);
        menu.openRelative();
    }

    function all(entry) {
        const menu = menuComponent.createObject(actions, { visualParent: entry.away });
        const model = entry.model, place = entry.place, url = model.LauncherUrlWithoutIcon;
        const isWindow = !model.IsLauncher && !model.IsStartup;

        if (model.IsGroupParent) {
            addWindows(menu, entry);
            add(menu, "", "", null, { separator: true });
        }
        for (const action of backend.jumpListActions(url, menu)) {
            if (typeof action !== "string") {
                menu.addMenuItem(itemComponent.createObject(menu, { action }));
            }
        }
        if (model.CanLaunchNewInstance) {
            add(menu, model.IsLauncher ? i18n("Open") : i18n("New window"), "window-new", () => tasks.requestNewInstance(place));
        }
        if (isWindow && desks.numberOfDesktops > 1 && model.IsVirtualDesktopsChangeable) {
            const move = add(menu, i18n("Move to desk"), "virtual-desktops");
            const list = submenuComponent.createObject(menu, { visualParent: move.action });
            for (let i = 0; i < desks.numberOfDesktops; ++i) {
                const id = desks.desktopIds[i];
                add(list, title(desks.desktopNames[i]), "", () => tasks.requestVirtualDesktops(place, [id]), {
                    checkable: true, checked: model.VirtualDesktops.indexOf(id) >= 0,
                });
            }
            add(list, i18n("All desks"), "", () => tasks.requestVirtualDesktops(place, []), {
                checkable: true, checked: model.IsOnAllVirtualDesktops,
            });
        }
        if (url.toString() !== "") {
            if (tasks.launcherPosition(url) < 0) {
                add(menu, i18n("Keep in the bar"), "window-pin", () => tasks.requestAddLauncher(model.LauncherUrl));
            } else {
                add(menu, i18n("Remove from the bar"), "window-unpin", () => tasks.requestRemoveLauncher(url));
            }
        }
        if (isWindow && model.IsClosable) {
            add(menu, "", "", null, { separator: true });
            add(menu, model.IsGroupParent ? i18n("Close all windows") : i18n("Close"), "window-close", () => tasks.requestClose(place));
        }
        menu.openRelative();
    }
}
