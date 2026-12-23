/*
    SPDX-FileCopyrightText: 2018-2020 Red Hat Inc
    SPDX-FileCopyrightText: 2020 Aleix Pol Gonzalez <aleixpol@kde.org>
    SPDX-FileCopyrightText: 2021 Vlad Zahorodnii <vlad.zahorodnii@kde.org>
    SPDX-FileCopyrightText: 2026 CAZO

    SPDX-License-Identifier: GPL-2.0-or-later
*/
#pragma once

#include "effect/effect.h"
#include "wayland/screencast_v1.h"

#include <QImage>
#include <QPointer>
#include <QTimer>

#include <memory>

namespace KWin
{

class Cursor;
class PipeWireCore;
class ScreencastStream;
class Window;

/* What a stream shows: a part of the desktop, or one window. */
class ScreencastSource : public QObject
{
    Q_OBJECT

public:
    virtual QSize size() const = 0; // in pixels
    virtual qreal scale() const = 0;
    virtual uint refreshRate() const = 0;

    virtual void resume() = 0;
    virtual void pause() = 0;
    virtual void render(QImage *target) = 0;

    virtual bool includesCursor(Cursor *cursor) const = 0;
    virtual QPointF origin() const = 0; // where its top left corner is on the desktop

Q_SIGNALS:
    void frame(const QRegion &damage);
    void closed();
};

/* One whole screen, or an area that can reach over several. */
class AreaSource : public ScreencastSource
{
    Q_OBJECT

public:
    AreaSource(const QRect &area, qreal scale, const QSize &size, const QList<Output *> &screens);

    QSize size() const override;
    qreal scale() const override;
    uint refreshRate() const override;
    void resume() override;
    void pause() override;
    void render(QImage *target) override;
    bool includesCursor(Cursor *cursor) const override;
    QPointF origin() const override;

    bool isActive() const;
    void painted(const QImage &picture, const RenderViewport &viewport, const QRegion &region, Output *screen);

private:
    void stop();

    const QRect m_area;
    const qreal m_scale;
    const QSize m_size;
    QList<Output *> m_screens;
    QImage m_picture; // the screen paints only what changed, so the rest is kept here
    bool m_active = false;
};

class WindowSource : public ScreencastSource
{
    Q_OBJECT

public:
    explicit WindowSource(Window *window);
    ~WindowSource() override;

    QSize size() const override;
    qreal scale() const override;
    uint refreshRate() const override;
    void resume() override;
    void pause() override;
    void render(QImage *target) override;
    bool includesCursor(Cursor *cursor) const override;
    QPointF origin() const override;

private:
    QPointer<Window> m_window;
    QTimer m_changed;
    bool m_active = false;
};

class ScreencastEffect : public Effect
{
    Q_OBJECT

public:
    ScreencastEffect();
    ~ScreencastEffect() override;

    void paintScreen(const RenderTarget &renderTarget, const RenderViewport &viewport, int mask, const QRegion &region, Output *screen) override;
    bool isActive() const override;
    int requestedEffectChainPosition() const override;

    static bool supported();

private:
    void streamScreen(ScreencastStreamV1Interface *request, Output *screen, ScreencastV1Interface::CursorMode mode);
    void streamRegion(ScreencastStreamV1Interface *request, const QRect &area, qreal scale, ScreencastV1Interface::CursorMode mode);
    void streamWindow(ScreencastStreamV1Interface *request, const QString &id, ScreencastV1Interface::CursorMode mode);
    void start(ScreencastStreamV1Interface *request, std::unique_ptr<ScreencastSource> source, const QString &name, ScreencastV1Interface::CursorMode mode);
    std::shared_ptr<PipeWireCore> connection();

    ScreencastV1Interface *m_interface;
    std::shared_ptr<PipeWireCore> m_connection;
    QList<QPointer<AreaSource>> m_areas;
};

} // namespace KWin
