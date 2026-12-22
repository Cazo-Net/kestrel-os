// The first Alt+Tab makes KWin load what the window switcher is made of, which takes seconds from a
// slow USB stick. This loads it once the desktop has settled. The switcher itself stays out: read
// from here, KWin finds a fault in it and shows no list at all.
import QtQuick

Timer {
    property var parts

    interval: 15000
    running: true
    onTriggered: parts = Qt.createComponent("Parts.qml", Component.Asynchronous)
}
