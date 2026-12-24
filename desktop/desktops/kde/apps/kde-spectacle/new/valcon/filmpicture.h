// The picture of a film for windows that are drawn without OpenGL, where Qt's VideoOutput stays empty.
// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QImage>
#include <QQmlEngine>
#include <QQuickPaintedItem>
#include <QVideoSink>

class FilmPicture : public QQuickPaintedItem
{
    Q_OBJECT
    QML_ELEMENT
public:
    explicit FilmPicture(QQuickItem *parent = nullptr);
    void paint(QPainter *painter) override;
    /** Under this name a MediaPlayer asks where to send its pictures */
    Q_INVOKABLE QVideoSink *videoSink();

private:
    QVideoSink m_sink;
    QImage m_image;
};
