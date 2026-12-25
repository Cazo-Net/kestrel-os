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
    QPainterPath path(QPointF(left + radius, top));
    path.lineTo(right - radius, top);
    path.quadTo(right, top, right, top + radius);
    path.lineTo(right, bottom - radius);
    path.quadTo(right, bottom, right - radius, bottom);
    path.lineTo(left + radius, bottom);
    path.quadTo(left, bottom, left, bottom - radius);
    path.lineTo(left, top + radius);
    path.quadTo(left, top, left + radius, top);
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
