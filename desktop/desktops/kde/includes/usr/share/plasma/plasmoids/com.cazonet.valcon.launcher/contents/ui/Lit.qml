import QtQuick
import QtQuick.Shapes
import org.kde.kirigami as Kirigami

// The card of light behind the chosen entry: round corners, one of them cut.
Shape {
    id: lit
    property int cut: 16
    property int radius: 11
    property bool strong: true
    ShapePath {
        strokeWidth: 1
        strokeColor: Qt.alpha(Kirigami.Theme.highlightColor, lit.strong ? 0.75 : 0.45)
        fillGradient: LinearGradient {
            x1: 0; y1: 0; x2: 0; y2: lit.height
            GradientStop { position: 0; color: Qt.alpha(Kirigami.Theme.highlightColor, lit.strong ? 0.3 : 0.2) }
            GradientStop { position: 1; color: Qt.alpha(Kirigami.Theme.highlightColor, 0.08) }
        }
        PathSvg {
            readonly property real w: lit.width - 0.5
            readonly property real h: lit.height - 0.5
            readonly property int r: lit.radius
            path: `M ${r + 0.5} 0.5 H ${w - r} A ${r} ${r} 0 0 1 ${w} ${r} V ${h - lit.cut} L ${w - lit.cut} ${h} H ${r} A ${r} ${r} 0 0 1 0.5 ${h - r} V ${r} A ${r} ${r} 0 0 1 ${r + 0.5} 0.5 Z`
        }
    }
}
