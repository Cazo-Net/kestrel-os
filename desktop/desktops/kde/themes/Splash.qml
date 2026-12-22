import QtQuick

// Shown between login and desktop. It continues the boot screen: same logo, name and bar.
Rectangle {
    id: splash
    property int stage
    gradient: Gradient {
        GradientStop { position: 0; color: Qt.darker("@BACKGROUND@", 1.15) }
        GradientStop { position: 1; color: "@BACKGROUND@" }
    }

    Item {
        id: mark
        anchors.centerIn: parent
        opacity: 0
        OpacityAnimator on opacity { from: 0; to: 1; duration: 400; easing.type: Easing.OutCubic }

        Image {
            y: -190
            anchors.horizontalCenter: parent.horizontalCenter
            source: "file:///usr/share/icons/hicolor/scalable/apps/valcon.svg"
            sourceSize: Qt.size(200, 200)
        }
        Text {
            y: 24
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Valcon OS"
            color: "@TEXT@"
            font { family: "Inter"; pixelSize: 34; weight: Font.DemiBold }
        }
        Rectangle {
            y: 140
            anchors.horizontalCenter: parent.horizontalCenter
            width: 240; height: 4; radius: 2
            color: Qt.alpha("@TEXT@", 0.15)
            Rectangle {
                width: parent.width * Math.min(splash.stage, 6) / 6
                height: parent.height; radius: parent.radius
                color: "@ACCENT@"
                Behavior on width { NumberAnimation { duration: 300; easing.type: Easing.OutCubic } }
            }
        }
    }
}
