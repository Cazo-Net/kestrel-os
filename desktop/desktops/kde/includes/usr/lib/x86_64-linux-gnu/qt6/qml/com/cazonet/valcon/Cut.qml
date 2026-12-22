import QtQuick

// A rectangle with its lower right corner cut off, the mark of Valcon's shapes.
Item {
    id: cut
    property color color
    property int corner: 16

    Rectangle {
        color: cut.color
        width: parent.width
        height: parent.height - cut.corner
    }
    Rectangle {
        color: cut.color
        y: parent.height - cut.corner
        width: parent.width - cut.corner
        height: cut.corner
    }
    // A picture, because the graphics card would leave the slope with steps.
    Image {
        x: parent.width - cut.corner
        y: parent.height - cut.corner
        width: cut.corner
        height: cut.corner
        sourceSize: Qt.size(cut.corner, cut.corner)
        source: "data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='8' height='8'>"
              + `<path d='M0 0H8L0 8Z' fill='${String(cut.color).replace("#", "%23")}'/></svg>`
    }
}
