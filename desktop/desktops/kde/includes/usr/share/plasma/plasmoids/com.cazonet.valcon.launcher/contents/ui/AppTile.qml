import QtQuick
import org.kde.kirigami as Kirigami

// One application in the grid: its icon with the name below.
App {
    id: tile

    required property int index
    required property var model
    entry: model
    height: Math.max(110, sheet.size * 8.4)     // two lines of large letters need more

    Rectangle {
        anchors { fill: parent; margins: 3 }
        radius: 10
        color: Qt.alpha(Kirigami.Theme.textColor, tile.chosen ? 0.1 : 0)
    }
    Kirigami.Icon {
        anchors.horizontalCenter: parent.horizontalCenter
        y: 11
        width: 48
        height: width
        source: tile.entry.decoration
        roundToIconSize: false
        animated: false
    }
    Text {
        anchors { top: parent.top; topMargin: 65; left: parent.left; right: parent.right; margins: 7 }
        text: tile.entry.display ?? ""
        textFormat: Text.PlainText
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        maximumLineCount: 2
        lineHeight: 0.92
        elide: Text.ElideRight
        color: Kirigami.Theme.textColor
        renderType: Text.NativeRendering
        font { family: Kirigami.Theme.defaultFont.family; pointSize: sheet.size * 0.98; weight: Font.Medium }
    }
}
