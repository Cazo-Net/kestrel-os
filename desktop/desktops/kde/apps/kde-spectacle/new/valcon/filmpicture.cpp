// SPDX-License-Identifier: GPL-3.0-or-later
#include "filmpicture.h"

#include <QPainter>
#include <QVideoFrame>

FilmPicture::FilmPicture(QQuickItem *parent)
    : QQuickPaintedItem(parent)
{
    connect(&m_sink, &QVideoSink::videoFrameChanged, this, [this](const QVideoFrame &frame) {
        if (isVisible() && frame.isValid()) {
            m_image = frame.toImage();
            update();
        }
    });
}

QVideoSink *FilmPicture::videoSink()
{
    return &m_sink;
}

void FilmPicture::paint(QPainter *painter)
{
    if (m_image.isNull()) {
        return;
    }
    QRectF place(QPointF(), QSizeF(m_image.size()).scaled(size(), Qt::KeepAspectRatio));
    place.moveCenter(boundingRect().center());
    painter->setRenderHint(QPainter::SmoothPixmapTransform);
    painter->drawImage(place, m_image);
}
