// Shown while Valcon is copied to the disk.
import QtQuick
import calamares.slideshow 1.0

Presentation {
    id: presentation

    function onActivate() { timer.running = true; }
    function onLeave() { timer.running = false; }

    Rectangle {
        anchors.fill: parent
        color: "#171614"
        z: -1
    }
    Timer {
        id: timer
        interval: 12000
        repeat: true
        onTriggered: presentation.goToNextSlide()
    }

    component Page: Slide {
        property string heading
        property string body
        Column {
            anchors.centerIn: parent
            width: Math.min(parent.width - 80, 560)
            spacing: 18
            Image {
                anchors.horizontalCenter: parent.horizontalCenter
                source: "logo.png"
                sourceSize.width: 112
                width: 112
                height: 112
                fillMode: Image.PreserveAspectFit
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                text: heading
                color: "#EFE8DE"
                font { family: "Hanken Valcon"; pixelSize: 28; weight: Font.DemiBold }
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter
                wrapMode: Text.WordWrap
                lineHeight: 1.35
                text: body
                color: "#A79E93"
                font { family: "Hanken Valcon"; pixelSize: 16 }
            }
        }
    }

    Page {
        heading: "Installing Valcon OS"
        body: "This takes a few minutes. You can keep using the desktop meanwhile."
    }
    Page {
        heading: "One bar at the bottom"
        body: "The falcon at the left opens the Start menu with your apps, folders and settings. The clock is in the middle, and the power button at the right."
    }
    Page {
        heading: "Make it yours"
        body: "Press Meta+C after the restart to change the theme, the bar and the shortcuts. Meta is the Windows key."
    }
    Page {
        heading: "Only you have the password"
        body: "Valcon has no default password. The one you chose unlocks the screen and allows administration with sudo."
    }
}
