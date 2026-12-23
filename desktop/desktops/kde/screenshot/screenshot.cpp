/*
    SPDX-FileCopyrightText: 2010 Martin Gräßlin <mgraesslin@kde.org>
    SPDX-FileCopyrightText: 2021 Vlad Zahorodnii <vlad.zahorodnii@kde.org>
    SPDX-FileCopyrightText: 2026 CAZO

    SPDX-License-Identifier: GPL-2.0-or-later
*/
#include "screenshot.h"
#include "screenshotdbusinterface2.h"

#include "core/output.h"
#include "core/pixelgrid.h"
#include "core/rendertarget.h"
#include "core/renderviewport.h"
#include "effect/effecthandler.h"
#include "effect/effectwindow.h"
#include "scene/itemrenderer_qpainter.h"
#include "scene/windowitem.h"

#include <QPainter>

namespace KWin
{

bool ScreenShotEffect::supported()
{
    return effects->compositingType() == QPainterCompositing && effects->waylandDisplay();
}

ScreenShotEffect::ScreenShotEffect()
    : m_dbusInterface2(new ScreenShotDBusInterface2(this))
{
    // A picture that waits for a screen that is gone would wait forever.
    connect(effects, &EffectsHandler::screenAdded, this, [this] {
        m_shots.clear();
    });
    connect(effects, &EffectsHandler::screenRemoved, this, [this] {
        m_shots.clear();
    });
}

ScreenShotEffect::~ScreenShotEffect() = default;

QFuture<QImage> ScreenShotEffect::scheduleScreenShot(Output *screen, ScreenShotFlags flags)
{
    return schedule(screen->geometry(), {screen}, flags);
}

QFuture<QImage> ScreenShotEffect::scheduleScreenShot(const QRect &area, ScreenShotFlags flags)
{
    QList<Output *> screens;
    const auto all = effects->screens();
    for (Output *screen : all) {
        if (screen->geometry().intersects(area)) {
            screens.append(screen);
        }
    }
    return schedule(area, screens, flags);
}

QFuture<QImage> ScreenShotEffect::schedule(const QRect &area, const QList<Output *> &screens, ScreenShotFlags flags)
{
    Shot shot;
    shot.flags = flags;
    shot.area = area;
    shot.missing = screens;
    shot.promise.start();
    const QFuture<QImage> future = shot.promise.future();
    if (screens.isEmpty()) {
        return future; // cancelled, because the promise ends here without a result
    }

    qreal scale = 1.0;
    if (flags & ScreenShotNativeResolution) {
        for (const Output *screen : screens) {
            scale = std::max(scale, screen->scale());
        }
    }
    shot.result = QImage(snapToPixelGrid(scaledRect(area, scale)).size(), QImage::Format_ARGB32_Premultiplied);
    shot.result.fill(Qt::transparent);
    shot.result.setDevicePixelRatio(scale);

    m_shots.push_back(std::move(shot));
    effects->addRepaint(area);
    return future;
}

/* A window is drawn on its own, so that nothing in front of it is in the picture. */
QFuture<QImage> ScreenShotEffect::scheduleScreenShot(EffectWindow *window, ScreenShotFlags flags)
{
    QPromise<QImage> promise;
    promise.start();
    const QFuture<QImage> future = promise.future();
    if (effects->isScreenLocked()) {
        return future;
    }

    QRectF geometry = window->expandedGeometry();
    if (window->hasDecoration() && !(flags & ScreenShotIncludeDecoration)) {
        geometry = window->clientGeometry();
    } else if (!(flags & ScreenShotIncludeShadow)) {
        geometry = window->frameGeometry();
    }
    const qreal scale = (flags & ScreenShotNativeResolution) && window->screen() ? window->screen()->scale() : 1.0;

    // Whole pixels, as the renderer rounds the geometry too.
    geometry = geometry.toRect();
    QImage image(snapToPixelGrid(scaledRect(geometry, scale)).size(), QImage::Format_ARGB32_Premultiplied);
    if (image.isNull()) {
        return future;
    }
    image.fill(Qt::transparent);

    // An own renderer, because the one of the screen can be in the middle of a picture.
    const RenderTarget target(&image);
    const RenderViewport viewport(geometry, scale, target);
    ItemRendererQPainter renderer;
    renderer.beginFrame(target, viewport);
    renderer.painter()->setRenderHint(QPainter::SmoothPixmapTransform);
    renderer.renderItem(target, viewport, window->windowItem(), PAINT_WINDOW_TRANSFORMED | PAINT_WINDOW_TRANSLUCENT, infiniteRegion(), WindowPaintData());
    renderer.endFrame();

    image.setDevicePixelRatio(scale);
    if (flags & ScreenShotIncludeCursor) {
        drawCursor(image, geometry.topLeft());
    }
    promise.addResult(image);
    promise.finish();
    return future;
}

void ScreenShotEffect::paintScreen(const RenderTarget &renderTarget, const RenderViewport &viewport, int mask, const QRegion &region, Output *screen)
{
    effects->paintScreen(renderTarget, viewport, mask, region, screen);

    const QImage *painted = renderTarget.image();
    if (!painted) {
        return;
    }
    std::erase_if(m_shots, [&](Shot &shot) {
        if (!shot.missing.removeOne(screen)) {
            return false;
        }
        const QRect part = shot.area & screen->geometry();
        QPainter painter(&shot.result);
        painter.setCompositionMode(QPainter::CompositionMode_Source);
        painter.setRenderHint(QPainter::SmoothPixmapTransform);
        // The buffer of the screen has no transparency, but its unused bytes can be anything.
        QImage opaque(painted->constBits(), painted->width(), painted->height(), painted->bytesPerLine(), QImage::Format_RGB32);
        painter.drawImage(QRectF(part.translated(-shot.area.topLeft())), opaque, viewport.mapToRenderTarget(QRectF(part)));
        painter.end();
        if (!shot.missing.isEmpty()) {
            return false;
        }
        if (shot.flags & ScreenShotIncludeCursor) {
            drawCursor(shot.result, shot.area.topLeft());
        }
        shot.promise.addResult(shot.result);
        shot.promise.finish();
        return true;
    });
}

void ScreenShotEffect::drawCursor(QImage &image, const QPointF &origin) const
{
    if (effects->isCursorHidden()) {
        return;
    }
    const PlatformCursorImage cursor = effects->cursorImage();
    if (cursor.image().isNull()) {
        return;
    }
    QPainter painter(&image);
    painter.setRenderHint(QPainter::SmoothPixmapTransform);
    painter.drawImage(effects->cursorPos() - cursor.hotSpot() - origin, cursor.image());
}

bool ScreenShotEffect::isActive() const
{
    return !m_shots.empty() && !effects->isScreenLocked();
}

int ScreenShotEffect::requestedEffectChainPosition() const
{
    return 0; // first in the chain, so everything is painted when it takes the picture
}

KWIN_EFFECT_FACTORY_SUPPORTED(ScreenShotEffect, "metadata.json", return ScreenShotEffect::supported();)

} // namespace KWin

#include "screenshot.moc"
#include "moc_screenshot.cpp"
