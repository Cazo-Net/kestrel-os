import QtQuick

// A rectangle with its lower right corner cut off, the mark of Valcon's shapes. For solid colors.
Item {
    id: cut
    property color color
    property int corner: 16
    property bool mirrored     // the lower left corner instead

    Rectangle {
        color: cut.color
        width: parent.width
        height: parent.height - cut.corner
    }
    Rectangle {
        color: cut.color
        x: cut.mirrored ? cut.corner : 0
        y: parent.height - cut.corner
        width: parent.width - cut.corner
        height: cut.corner
    }
    // The slope is one side of this square. A turned rectangle gets smooth edges from every way of
    // drawing. A picture would not: the lock screen loads none that is written into the code.
    Rectangle {
        color: cut.color
        width: Math.floor(cut.corner * Math.SQRT2)
        height: width
        x: (cut.mirrored ? cut.corner : parent.width - cut.corner) - width / 2
        y: parent.height - cut.corner - width / 2
        rotation: 45
        antialiasing: true
    }
}
