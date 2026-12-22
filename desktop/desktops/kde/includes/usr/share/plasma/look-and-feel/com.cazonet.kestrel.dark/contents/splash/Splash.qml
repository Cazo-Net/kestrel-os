import QtQuick

Rectangle {
    property int stage
    color: "#0A0E16"

    Image {
        id: logo
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -height / 4
        source: "file:///usr/share/icons/hicolor/scalable/apps/kestrel.svg"
        sourceSize: Qt.size(160, 160)
    }
    Text {
        id: label
        anchors { top: logo.bottom; topMargin: 16; horizontalCenter: parent.horizontalCenter }
        text: "Kestrel OS"
        color: "#E6EAF0"
        font { family: "Inter"; pixelSize: 28; weight: Font.DemiBold }
    }
    Rectangle {
        anchors { top: label.bottom; topMargin: 32; horizontalCenter: parent.horizontalCenter }
        width: 200; height: 3; radius: 1.5
        color: Qt.alpha("#E6EAF0", 0.15)
        Rectangle {
            width: parent.width * Math.min(stage, 6) / 6
            height: parent.height; radius: parent.radius
            color: "#F09E48"
            Behavior on width { NumberAnimation { duration: 250 } }
        }
    }
}
