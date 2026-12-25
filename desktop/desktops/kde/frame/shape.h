// The shape of Valcon's parts: round corners. The lower right one was cut off before Plume, and callers may still say how much.
// The windows written in Python draw the same with surface.py.
#pragma once

#include <QLinearGradient>
#include <QPainter>
#include <QPainterPath>

namespace Shape
{
inline QPainterPath outline(const QRectF &box, qreal radius, qreal /*cut*/ = 0)
{
    const qreal left = box.left(), top = box.top(), right = box.right(), bottom = box.bottom();
    const qreal least = qMin(box.width(), box.height());
    radius = qMin(radius, least / 2);
    // Parts of a circle, so that a switch and its knob are round at their ends
    const qreal turn = 2 * radius;
    QPainterPath path(QPointF(left + radius, top));
    path.arcTo(right - turn, top, turn, turn, 90, -90);
    path.arcTo(right - turn, bottom - turn, turn, turn, 0, -90);
    path.arcTo(left, bottom - turn, turn, turn, 270, -90);
    path.arcTo(left, top, turn, turn, 180, -90);
    path.closeSubpath();
    return path;
}

// From one color at the top to another at the bottom, as if light fell on it from above.
inline QLinearGradient lit(const QRectF &box, const QColor &top, const QColor &bottom)
{
    QLinearGradient gradient(box.topLeft(), box.bottomLeft());
    gradient.setColorAt(0, top);
    gradient.setColorAt(1, bottom);
    return gradient;
}
}
