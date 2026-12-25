import QtQuick
import QtQuick.Shapes
import org.kde.kirigami as Kirigami

// A card as in Valcon's apps: round corners and a thin line around it.
Shape {
    id: card
    property int radius: 14
    property real warm              // how much of the accent color is in it
    property bool solid: true       // or only a veil over what lies below
    property color edge: warm > 0 ? Qt.alpha(accent, 0.15 + warm * 0.4) : over(0.17)

    // The login screen has colors of its own
    property color base: Kirigami.Theme.backgroundColor
    property color ink: Kirigami.Theme.textColor
    property color accent: Kirigami.Theme.highlightColor
    function over(part) {
        return solid ? Kirigami.ColorUtils.linearInterpolation(base, ink, part)
                     : Qt.alpha(ink, part);
    }
    // The light on it. A light theme's text would make it darker, so there it is some white instead.
    function lit(part, share) {
        const plain = solid && base.hslLightness > 0.5 ? Kirigami.ColorUtils.linearInterpolation(base, "white", part * 8) : over(part);
        return warm > 0 ? solid ? Qt.tint(plain, Qt.alpha(accent, warm * share)) : Qt.alpha(accent, warm * share) : plain;
    }

    ShapePath {
        strokeWidth: 1
        strokeColor: card.edge
        fillGradient: LinearGradient {
            x1: 0; y1: 0; x2: 0; y2: card.height
            GradientStop { position: 0; color: card.lit(0.055, 0.6) }
            GradientStop { position: 1; color: card.lit(0.02, 0.45) }
        }
        PathSvg {
            readonly property real w: card.width - 0.5
            readonly property real h: card.height - 0.5
            readonly property int r: card.radius
            path: `M ${r + 0.5} 0.5 H ${w - r} A ${r} ${r} 0 0 1 ${w} ${r + 0.5} V ${h - r} A ${r} ${r} 0 0 1 ${w - r} ${h} H ${r + 0.5} A ${r} ${r} 0 0 1 0.5 ${h - r} V ${r + 0.5} A ${r} ${r} 0 0 1 ${r + 0.5} 0.5 Z`
        }
    }
}
