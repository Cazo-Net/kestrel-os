// The look of a window's frame: its sizes, the round corners, the light at the top and the signs on the buttons. KWin's
// decoration (decoration/) and the terminal, which draws a header of its own (style/terminal.cpp),
// share it.
#pragma once

#include <QFile>
#include <QFontInfo>
#include <QHash>
#include <QIcon>
#include <QLinearGradient>
#include <QPainter>
#include <QPainterPath>

namespace Frame
{
constexpr qreal Line = 1;
constexpr qreal Round = 12;     // the upper corners
constexpr qreal Foot = 9;       // the strip below the contents, where the lower corners have room to be round

// All sizes are shares of the title font.
struct Sizes {
    explicit Sizes(const QFont &title)
        : font(QFontInfo(title).pixelSize())
    {
    }
    const qreal font;
    const qreal header = qRound(font * 2.6);
    const qreal icon = qRound(font * 1.22);
    const qreal edge = qRound(font * 1.1);   // free space left of the icon and right of the title
    const qreal gap = qRound(font * 0.6);
};

inline QColor mix(const QColor &a, const QColor &b, qreal t)
{
    return QColor::fromRgbF(a.redF() + (b.redF() - a.redF()) * t,
                            a.greenF() + (b.greenF() - a.greenF()) * t,
                            a.blueF() + (b.blueF() - a.blueF()) * t);
}

// The line drawing for a program, or the program's own icon where there is none. A program names
// its icon itself, so the name must not lead to another folder.
inline void icon(QPainter *p, const QIcon &own, const QRectF &place, const QColor &color)
{
    static QHash<QString, QPixmap> drawn;
    const QString name = own.name();
    const qreal scale = p->device()->devicePixelRatioF();
    const QString key = QStringLiteral("%1 %2 %3 %4").arg(name, color.name()).arg(place.width()).arg(scale);
    auto known = drawn.constFind(key);
    if (known == drawn.constEnd()) {
        QPixmap picture;
        const QString file = QStringLiteral("/usr/share/valcon/lines/app/%1.svg").arg(name);
        if (!name.isEmpty() && !name.contains(QLatin1Char('/')) && QFile::exists(file)) {
            picture = QIcon(file).pixmap(place.size().toSize(), scale);
            QPainter tint(&picture);
            tint.setCompositionMode(QPainter::CompositionMode_SourceIn);
            tint.fillRect(QRectF(QPointF(), place.size()), color);
        }
        if (drawn.size() > 200) {
            drawn.clear();
        }
        known = drawn.insert(key, picture);
    }
    if (known->isNull()) {
        own.paint(p, place.toRect());
    } else {
        p->drawPixmap(place.topLeft(), *known);
    }
}

// The shape of a window: all corners round, unless it fills the screen.
inline QPainterPath shape(const QRectF &frame, bool round)
{
    QPainterPath path;
    if (!round) {
        path.addRect(frame);
        return path;
    }
    const qreal up = 2 * Round, down = 2 * Foot;
    path.moveTo(frame.left(), frame.top() + Round);
    path.arcTo(frame.left(), frame.top(), up, up, 180, -90);
    path.arcTo(frame.right() - up, frame.top(), up, up, 90, -90);
    path.arcTo(frame.right() - down, frame.bottom() - down, down, down, 0, -90);
    path.arcTo(frame.left(), frame.bottom() - down, down, down, 270, -90);
    path.closeSubpath();
    return path;
}

// The header is a little lighter at its top, as if light fell on it.
inline void header(QPainter *p, const QRectF &place, const QColor &color, const QColor &text)
{
    QLinearGradient light(place.topLeft(), place.bottomLeft());
    light.setColorAt(0, mix(color, text, .075));
    light.setColorAt(1, mix(color, text, .02));
    p->fillRect(place, light);
}

// What a button stands on while the pointer is there.
inline void spot(QPainter *p, const QRectF &cell, const Sizes &sizes, const QColor &color)
{
    const qreal size = qRound(sizes.header * .76);
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->setPen(Qt::NoPen);
    p->setBrush(color);
    p->drawEllipse(QRectF(cell.center() - QPointF(size / 2, size / 2), QSizeF(size, size)));
    p->restore();
}

enum class Sign { Close, Minimize, Maximize, Restore, Plus };

// Signs are drawn on a grid of 24 by 24, like the icons.
inline void beginSign(QPainter *p, const QPointF &center, const Sizes &sizes, const QColor &color)
{
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->translate(center);
    p->scale(sizes.icon / 24, sizes.icon / 24);
    p->setPen(QPen(color, 1.9, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin));
    p->setBrush(Qt::NoBrush);
}

inline void sign(QPainter *p, Sign sign, const QPointF &center, const Sizes &sizes, const QColor &color)
{
    beginSign(p, center, sizes, color);
    switch (sign) {
    case Sign::Close:
        p->drawLine(QPointF(-7, -7), QPointF(7, 7));
        p->drawLine(QPointF(-7, 7), QPointF(7, -7));
        break;
    case Sign::Minimize:
        p->drawPolyline(QPolygonF{QPointF(-8.5, -4), QPointF(0, 4.5), QPointF(8.5, -4)});
        break;
    case Sign::Maximize:
        p->drawPolyline(QPolygonF{QPointF(-8.5, 4), QPointF(0, -4.5), QPointF(8.5, 4)});
        break;
    case Sign::Restore:
        p->drawPolygon(QPolygonF{QPointF(0, -8), QPointF(8, 0), QPointF(0, 8), QPointF(-8, 0)});
        break;
    case Sign::Plus:
        p->drawLine(QPointF(-7, 0), QPointF(7, 0));
        p->drawLine(QPointF(0, -7), QPointF(0, 7));
        break;
    }
    p->restore();
}

// The line around a window. The active one has a light in the middle of its upper edge.
inline void outline(QPainter *p, const QRectF &frame, const QColor &line, const QColor &light)
{
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->setPen(QPen(line, Line));
    p->setBrush(Qt::NoBrush);
    p->drawPath(shape(frame.adjusted(Line / 2, Line / 2, -Line / 2, -Line / 2), true));
    if (light.alpha()) {
        const qreal wide = qMin(frame.width() * .5, 360.);
        const QRectF place(qRound(frame.center().x() - wide / 2), frame.top(), wide, 2);
        QLinearGradient fade(place.topLeft(), place.topRight());
        fade.setColorAt(0, Qt::transparent);
        fade.setColorAt(.5, light);
        fade.setColorAt(1, Qt::transparent);
        p->fillRect(place, fade);
    }
    p->restore();
}

inline QColor edge(const QColor &window, const QColor &text, bool active)
{
    return mix(window, text, active ? .24 : .13);
}
}
