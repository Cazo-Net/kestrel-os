// SPDX-License-Identifier: GPL-3.0-or-later
#include "litcard.h"

#include "look.h"
#include "shape.h"

#include <QApplication>
#include <QEvent>
#include <QPainter>
#include <QQuickWindow>

LitCard::LitCard(QQuickItem *parent)
    : QQuickPaintedItem(parent)
{
    connect(this, &LitCard::changed, this, [this] {
        update();
    });
}

QColor LitCard::accent() const
{
    return QApplication::palette().color(QPalette::Active, QPalette::Highlight);
}

void LitCard::paint(QPainter *painter)
{
    const QRectF room(QPointF(), size());
    if (room.width() < 4 || room.height() < 4) {
        return;
    }
    Look::card(painter, room, m_radius, m_cut, m_lift, m_warm, m_framed);
    if (m_picture.isEmpty()) {
        return;
    }
    const QPixmap light = Look::light(m_picture, qRound(room.height()), window() ? window()->effectiveDevicePixelRatio() : 1);
    painter->save();
    painter->setClipPath(::Shape::outline(room.adjusted(1, 1, -1, -1), m_radius, m_cut));
    painter->drawPixmap(QPointF(room.width() - light.deviceIndependentSize().width(), 0), light);
    painter->restore();
}

void LitCard::itemChange(ItemChange change, const ItemChangeData &value)
{
    if (change == ItemSceneChange) {
        if (window()) {
            window()->removeEventFilter(this);
        }
        if (value.window) {
            value.window->installEventFilter(this);
        }
    }
    QQuickPaintedItem::itemChange(change, value);
}

// The colors are those of the desktop's theme, also after it changes
bool LitCard::eventFilter(QObject *watched, QEvent *event)
{
    if (event->type() == QEvent::ApplicationPaletteChange) {
        Q_EMIT changed();
    }
    return QQuickPaintedItem::eventFilter(watched, event);
}

#include "moc_litcard.cpp"
