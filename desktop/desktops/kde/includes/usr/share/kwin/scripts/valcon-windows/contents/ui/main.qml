import QtQuick
import org.kde.kwin

// KWin draws its overview of all windows only with 3D graphics. Without them, as in most virtual
// machines, its shortcut would do nothing. It then lists the windows in the search instead.
Item {
    Component.onCompleted: overview.call()

    DBusCall {
        id: overview
        service: "org.kde.KWin"
        path: "/Effects"
        dbusInterface: "org.kde.kwin.Effects"
        method: "isEffectSupported"
        arguments: ["overview"]
        onFinished: answer => shortcut.active = !answer[0]
    }

    // With the name that KWin gives the overview's shortcut, it has the keys that the user chose for that.
    Loader {
        id: shortcut
        active: false
        sourceComponent: ShortcutHandler {
            name: "Overview"
            text: "Toggle Overview"
            sequence: "Meta+W"
            onActivated: {
                empty.call();
                list.call();
            }
        }
    }

    // The search keeps its last words, and looks again only when they change.
    DBusCall {
        id: empty
        service: "org.kde.krunner"
        path: "/App"
        dbusInterface: "org.kde.krunner.App"
        method: "displaySingleRunner"
        arguments: ["windows"]
    }

    DBusCall {
        id: list
        service: "org.kde.krunner"
        path: "/App"
        dbusInterface: "org.kde.krunner.App"
        method: "querySingleRunner"
        arguments: ["windows", "window"]
    }
}
