import QtQuick
import QtQuick.Shapes
import org.kde.kirigami as Kirigami

// A card as in Valcon's apps: round corners, the lower right one cut, and light from above.
Shape {
    id: card
    property int radius: 14
    property int cut: 22            // 0: round there too
    property real warm              // how much of the accent color is in it
    property bool solid: true       // or only a veil over what lies below
    property color edge: warm > 0 ? Qt.alpha(accent, 0.25 + warm * 1.7) : over(0.17)

    // The login screen has colors of its own
    property color base: Kirigami.Theme.backgroundColor
    property color ink: Kirigami.Theme.textColor
    property color accent: Kirigami.Theme.highlightColor
    function over(part) {
        return solid ? Kirigami.ColorUtils.linearInterpolation(base, ink, part)
                     : Qt.alpha(ink, part);
    }
    function lit(part, share) {
        return warm > 0 && !solid ? Qt.alpha(accent, warm * share) : warm > 0 ? Qt.tint(over(part), Qt.alpha(accent, warm * share)) : over(part);
    }

    ShapePath {
        strokeWidth: 1
        strokeColor: card.edge
        fillGradient: LinearGradient {
            x1: 0; y1: 0; x2: 0; y2: card.height
            GradientStop { position: 0; color: card.lit(0.055, 1) }
            GradientStop { position: 1; color: card.lit(0.02, 0.27) }
        }
        PathSvg {
            readonly property real w: card.width - 0.5
            readonly property real h: card.height - 0.5
            readonly property int r: card.radius
            readonly property string corner: card.cut > 0 ? `V ${h - card.cut} L ${w - card.cut} ${h}` : `V ${h - r} A ${r} ${r} 0 0 1 ${w - r} ${h}`
            path: `M ${r + 0.5} 0.5 H ${w - r} A ${r} ${r} 0 0 1 ${w} ${r + 0.5} ${corner} H ${r + 0.5} A ${r} ${r} 0 0 1 0.5 ${h - r} V ${r + 0.5} A ${r} ${r} 0 0 1 ${r + 0.5} 0.5 Z`
        }
    }
}
