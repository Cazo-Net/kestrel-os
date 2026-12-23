/*
    Screenshots when KWin draws without 3D graphics, as in a virtual machine.

    KWin's own screenshot effect only loads with OpenGL, and then Spectacle ends as soon as it
    starts. This one loads in the other case. The class has the name and the functions that
    KWin's D-Bus part (screenshotdbusinterface2, unchanged from KWin 6.3.6) expects.

    SPDX-FileCopyrightText: 2010 Martin Gräßlin <mgraesslin@kde.org>
    SPDX-FileCopyrightText: 2021 Vlad Zahorodnii <vlad.zahorodnii@kde.org>
    SPDX-FileCopyrightText: 2026 CAZO

    SPDX-License-Identifier: GPL-2.0-or-later
*/
#pragma once

#include "effect/effect.h"

#include <QFuture>
#include <QImage>
#include <QPromise>

#include <memory>
#include <vector>

namespace KWin
{

enum ScreenShotFlag {
    ScreenShotIncludeDecoration = 0x1, ///< Include window titlebar and borders
    ScreenShotIncludeCursor = 0x2, ///< Include the cursor
    ScreenShotNativeResolution = 0x4, ///< Take the screenshot at the native resolution
    ScreenShotIncludeShadow = 0x8, ///< Include the window shadow
};
Q_DECLARE_FLAGS(ScreenShotFlags, ScreenShotFlag)

class ScreenShotDBusInterface2;

class ScreenShotEffect : public Effect
{
    Q_OBJECT

public:
    ScreenShotEffect();
    ~ScreenShotEffect() override;

    /* A future is cancelled if the picture can't be taken, for example because the screen is removed. */
    QFuture<QImage> scheduleScreenShot(Output *screen, ScreenShotFlags flags = {});
    QFuture<QImage> scheduleScreenShot(const QRect &area, ScreenShotFlags flags = {});
    QFuture<QImage> scheduleScreenShot(EffectWindow *window, ScreenShotFlags flags = {});

    void paintScreen(const RenderTarget &renderTarget, const RenderViewport &viewport, int mask, const QRegion &region, Output *screen) override;
    bool isActive() const override;
    int requestedEffectChainPosition() const override;

    static bool supported();

private:
    /* An area, or one whole screen, which is put together while its screens are painted. */
    struct Shot
    {
        QPromise<QImage> promise;
        ScreenShotFlags flags;
        QRect area;
        QImage result;
        QList<Output *> missing;
    };

    QFuture<QImage> schedule(const QRect &area, const QList<Output *> &screens, ScreenShotFlags flags);
    void drawCursor(QImage &image, const QPointF &origin) const;

    std::vector<Shot> m_shots;
    std::unique_ptr<ScreenShotDBusInterface2> m_dbusInterface2;
};

} // namespace KWin

Q_DECLARE_OPERATORS_FOR_FLAGS(KWin::ScreenShotFlags)
