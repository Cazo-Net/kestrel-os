// The look of a window's header: its sizes, the slanted tab and the signs on the buttons. KWin's
// decoration (decoration/) and the terminal, which draws a header of its own (style/terminal.cpp),
// share it.
#pragma once

#include <QFile>
#include <QFontInfo>
#include <QHash>
#include <QIcon>
#include <QPainter>
#include <QPainterPath>

namespace Frame
{
constexpr qreal Line = 1;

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
    const qreal slant = qRound(font * 1.36);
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

// The tab, from its left edge to where the title ends at the top. The slant comes on top of that.
inline void tab(QPainter *p, qreal left, qreal end, const Sizes &sizes, qreal height, const QColor &color)
{
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->setPen(Qt::NoPen);
    p->setBrush(color);
    p->drawPolygon(QPolygonF{{left, 0}, {end, 0}, {end + sizes.slant, height}, {left, height}});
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
    p->setPen(QPen(color, 1.7, Qt::SolidLine, Qt::SquareCap, Qt::MiterJoin));
    p->setBrush(Qt::NoBrush);
}

inline void sign(QPainter *p, Sign sign, const QPointF &center, const Sizes &sizes, const QColor &color)
{
    beginSign(p, center, sizes, color);
    switch (sign) {
    case Sign::Close:
        p->drawLine(QPointF(-6, -6), QPointF(6, 6));
        p->drawLine(QPointF(-6, 6), QPointF(6, -6));
        break;
    case Sign::Minimize:
        p->drawLine(QPointF(-6.5, 0), QPointF(6.5, 0));
        break;
    case Sign::Maximize:
        p->drawRect(QRectF(-6.5, -6.5, 13, 13));
        break;
    case Sign::Restore:
        p->drawRect(QRectF(-6.5, -3.5, 10, 10));
        p->drawPolyline(QPolygonF{QPointF(-2.5, -6.5), QPointF(6.5, -6.5), QPointF(6.5, 2.5)});
        break;
    case Sign::Plus:
        p->drawLine(QPointF(-7, 0), QPointF(7, 0));
        p->drawLine(QPointF(0, -7), QPointF(0, 7));
        break;
    }
    p->restore();
}

// The line around a window.
inline void outline(QPainter *p, const QRectF &frame, const QColor &color)
{
    p->fillRect(QRectF(frame.left(), frame.top(), frame.width(), Line), color);
    p->fillRect(QRectF(frame.left(), frame.bottom() - Line, frame.width(), Line), color);
    p->fillRect(QRectF(frame.left(), frame.top(), Line, frame.height()), color);
    p->fillRect(QRectF(frame.right() - Line, frame.top(), Line, frame.height()), color);
}
}
