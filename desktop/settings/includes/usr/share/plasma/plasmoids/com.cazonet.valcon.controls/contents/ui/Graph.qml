// What a connection carried in the last minute: one thin line down, one up.
import QtQuick
import QtQuick.Shapes
import org.kde.kirigami as Kirigami

Item {
    id: graph

    property var down: []               // bytes per second, the newest last
    property var up: []
    readonly property int most: 30      // values kept
    readonly property real peak: Math.max(20000, ...down, ...up)

    function add(list, value) {
        return [...list, value].slice(-most);
    }
    function line(list) {
        const step = width / (most - 1), start = most - list.length;
        return list.map((value, at) => Qt.point(Math.round((start + at) * step), Math.round(height - 1 - value / peak * (height - 3))));
    }

    implicitHeight: 44

    Repeater {      // three faint lines to read the height against
        model: 3
        Rectangle {
            required property int index
            y: Math.round(index * (graph.height - 1) / 2)
            width: graph.width
            height: 1
            color: Kirigami.Theme.textColor
            opacity: 0.08
        }
    }
    Shape {
        anchors.fill: parent
        visible: graph.down.length > 1
        ShapePath {
            strokeWidth: 1.5
            strokeColor: Qt.alpha(Kirigami.Theme.textColor, 0.45)
            fillColor: "transparent"
            joinStyle: ShapePath.RoundJoin
            PathPolyline { path: graph.line(graph.up) }
        }
        ShapePath {
            strokeWidth: 1.5
            strokeColor: Kirigami.Theme.highlightColor
            fillColor: "transparent"
            joinStyle: ShapePath.RoundJoin
            PathPolyline { path: graph.line(graph.down) }
        }
    }
}
