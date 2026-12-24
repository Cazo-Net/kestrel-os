/*
    SPDX-FileCopyrightText: 2026 The Valcon authors

    SPDX-License-Identifier: GPL-2.0-or-later
*/

#include "parts.h"

#include "look.h"

#include <QPainter>
#include <QPainterPath>

namespace Gwenview
{
static const qreal PLATE = 10, PICTURE = 6;

void drawPlate(QPainter *painter, const QRect &rect, const QPalette &palette, bool selected, bool underMouse, bool focus)
{
    if (!selected && !underMouse && !focus) {
        return;
    }
    const QColor accent = palette.color(QPalette::Active, QPalette::Highlight);
    const QColor text = palette.color(QPalette::Active, QPalette::Text);
    const auto faint = [](QColor color, float opacity) {
        color.setAlphaF(opacity);
        return color;
    };
    painter->save();
    painter->setRenderHint(QPainter::Antialiasing);
    painter->setBrush(selected ? faint(accent, underMouse ? .3f : .2f) : underMouse ? faint(text, .08f) : QBrush(Qt::NoBrush));
    painter->setPen(selected ? QPen(faint(accent, focus ? 1.f : .55f), 1) : focus ? QPen(faint(accent, .8f), 1) : QPen(faint(text, .12f), 1));
    painter->drawRoundedRect(QRectF(rect).adjusted(.5, .5, -.5, -.5), PLATE, PLATE);
    painter->restore();
}

void drawPicture(QPainter *painter, const QRect &rect, const QPixmap &pixmap, const QPalette &palette)
{
    if (pixmap.hasAlphaChannel()) {
        painter->drawPixmap(rect.topLeft(), pixmap);
        return;
    }
    QPainterPath shape;
    shape.addRoundedRect(QRectF(rect), PICTURE, PICTURE);
    painter->save();
    painter->setRenderHint(QPainter::Antialiasing);
    painter->setClipPath(shape, Qt::IntersectClip);
    painter->drawPixmap(rect.topLeft(), pixmap);
    painter->restore();
    // a thin line, so that a picture in the color of the page still has an edge
    QColor edge = palette.color(QPalette::Active, QPalette::Text);
    edge.setAlphaF(.16f);
    painter->save();
    painter->setRenderHint(QPainter::Antialiasing);
    painter->setPen(QPen(edge, 1));
    painter->setBrush(Qt::NoBrush);
    painter->drawRoundedRect(QRectF(rect).adjusted(.5, .5, -.5, -.5), PICTURE, PICTURE);
    painter->restore();
}

Message::Message(QWidget *parent)
    : KMessageWidget(parent)
{
    setContentsMargins(12, 6, 8, 6); // the card's edge and some room inside it
}

void Message::paintEvent(QPaintEvent *)
{
    QPainter painter(this);
    Look::card(&painter, QRectF(rect()).adjusted(4, 4, -4, -4), 10, 0, 0, messageType() == Error || messageType() == Warning ? .12 : .05);
}

} // namespace

#include "moc_parts.cpp"
