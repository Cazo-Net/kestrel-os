import QtCore
import QtQuick
import QtQuick.Window

// The loading screen for KDE's own program. Valcon starts loading.c instead, which shows the same
// without loading Qt Quick. This one is left for KDE's settings, and for a session where loading.c
// can't work. It begins with the picture that the boot screen ends with, so that both are one. The
// falcon appears where it was and circles the lit mark until the desktop is there, in the boot
// screen's own pictures. generate.py draws the pictures and fills in the @values@.
Rectangle {
    id: splash
    property int stage              // set by Plasma
    property int number: @FIRST@ + goneOn() % @ROUND@   // of the falcon's picture
    property real pace: 1           // time between two pictures on average, in pictures
    property int step: 1            // how many pictures the falcon moves on at once
    property real shown: 0          // when the last picture was on the display
    property bool drawing: false
    color: "black"

    // How many pictures of the round have passed since boot-end.c, which wrote this file, left one.
    function goneOn() {
        const file = new XMLHttpRequest();
        try {
            file.open("GET", "file:///run/valcon-falcon", false);
            file.send();
            const [picture, , time] = file.responseText.trim().split(/ +/).map(Number);
            const passed = Math.round((Date.now() / 1000 - time) * @PER_SECOND@);
            return passed >= 0 && picture >= @FIRST@ ? picture - @FIRST@ + passed : 0;
        } catch (error) {
            return 0;
        }
    }

    Connections {
        target: splash.Window.window

        // Plasma closes its loading screen after 30 seconds. On a slow computer that would leave
        // a black screen, so it stays until the desktop is there. After 3 minutes systemd ends it.
        function onClosing(close) { close.accepted = false; }

        function onFrameSwapped() { splash.drawing = false; }
    }

    // All steps are alike, because the eye sees an uneven one as a stutter. A computer that needs
    // longer for a picture takes longer steps, and after a delay the falcon goes on from where it is.
    Timer {
        id: clock
        interval: 1000 / @PER_SECOND@
        repeat: true
        running: true
        onTriggered: {
            const now = Date.now();
            if (splash.drawing && now - splash.shown < 1000 && now >= splash.shown) return;
            const passed = (now - splash.shown) * @PER_SECOND@ / 1000;
            splash.pace += (Math.max(0, Math.min(passed, 8)) - splash.pace) / 16;
            splash.shown = now;
            if (Math.abs(splash.pace - splash.step) > .7) splash.step = Math.max(1, Math.round(splash.pace));
            splash.drawing = true;
            splash.number = @FIRST@ + (splash.number - @FIRST@ + splash.step) % @ROUND@;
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
            z: 1
            source: "images/name.png"
        }
        Image {
            readonly property var places: [@PLACES@]
            x: places[splash.number][0]
            y: places[splash.number][1]
            cache: false
            onStatusChanged: if (status === Image.Error) clock.stop()  // the lit mark remains
            NumberAnimation on opacity { from: 0; to: 1; duration: 400 }
            source: StandardPaths.writableLocation(StandardPaths.RuntimeLocation) + "/valcon-startup/" + splash.number + ".png"
        }
    }
}
