import QtCore
import QtQuick
import QtQuick.Window

// Shown between login and desktop. It begins with the picture that the boot screen ends with, so
// that both are one. Then the falcon comes back and circles the lit mark, in the boot screen's own
// pictures. The desktop needs the processor now, so they take a quarter of one core at most. See
// also plasma-ksplash.service.d/valcon.conf. generate.py draws the pictures and fills in the
// @values@.
Rectangle {
    id: splash
    property int stage              // set by Plasma
    property int number: -1         // of the falcon's picture
    property real began: Date.now()
    property real drawing: 0        // when the last picture was begun
    property real rest: 0           // no picture before this moment
    property real seen: Date.now()  // when the timer below last ran
    color: "black"

    Connections {
        target: splash.Window.window

        // Plasma closes its loading screen after 30 seconds. On a slow computer that would leave
        // a black screen, so it stays until the desktop is there. After 3 minutes systemd ends it.
        function onClosing(close) { close.accepted = false; }

        function onFrameSwapped() {
            const now = Date.now();
            if (splash.drawing) splash.rest = now + 3 * (now - splash.drawing);
            splash.drawing = 0;
        }
    }

    // The falcon follows the clock. A slow or busy computer draws fewer pictures, not a slower
    // falcon.
    Timer {
        id: clock
        interval: 1000 / @PER_SECOND@
        repeat: true
        running: true
        onTriggered: {
            const now = Date.now(), passed = now - splash.seen;
            splash.seen = now;
            if (passed < 0 || passed > 5000) {
                // The system has just set its clock. The falcon flies on from where it is.
                splash.began += passed;
                splash.rest = now;
                splash.drawing = 0;
            }
            if (now < splash.rest) return;
            const n = Math.floor((now - splash.began) * @PER_SECOND@ / 1000);
            splash.drawing = now;
            splash.number = n < @FIRST@ ? n : @FIRST@ + (n - @ARRIVAL@) % @ROUND@;
        }
    }

    Item {   // the pictures keep their size, whatever scale the desktop uses
        id: scene
        readonly property real nameY: Math.min(@NAME_Y@, height / 2 + splash.height / scale / 2 - 50)
        width: @WIDTH@
        height: @HEIGHT@
        anchors.centerIn: parent
        scale: 1 / Screen.devicePixelRatio

        Image { x: @STILL_X@; y: @STILL_Y@; source: "images/still.png" }
        Image {
            anchors.horizontalCenter: parent.horizontalCenter
            y: scene.nameY - 22
            source: "images/name.png"
        }
        Image {
            readonly property var places: [@PLACES@]
            visible: splash.number >= 0
            x: visible ? places[splash.number][0] : 0
            y: visible ? places[splash.number][1] : 0
            cache: false
            onStatusChanged: if (status === Image.Error) clock.stop()  // the lit mark remains
            source: visible ? StandardPaths.writableLocation(StandardPaths.RuntimeLocation) + "/valcon-startup/" + splash.number + ".png" : ""
        }
    }
}
