/*
    SPDX-FileCopyrightText: 2018-2020 Red Hat Inc
    SPDX-FileCopyrightText: 2020 Aleix Pol Gonzalez <aleixpol@kde.org>
    SPDX-FileCopyrightText: 2021 Vlad Zahorodnii <vlad.zahorodnii@kde.org>
    SPDX-FileCopyrightText: 2026 CAZO

    SPDX-License-Identifier: GPL-2.0-or-later
*/
#include "screencast.h"
#include "pipewirecore.h"
#include "stream.h"

#include "core/output.h"
#include "core/outputbackend.h"
#include "core/rendertarget.h"
#include "core/renderviewport.h"
#include "cursor.h"
#include "effect/effecthandler.h"
#include "input.h"
#include "main.h"
#include "scene/itemrenderer_qpainter.h"
#include "scene/windowitem.h"
#include "wayland/output.h"
#include "window.h"
#include "workspace.h"

#include <KLocalizedString>

#include <QPainter>

namespace KWin
{

AreaSource::AreaSource(const QRect &area, qreal scale, const QSize &size, const QList<Output *> &screens)
    : m_area(area)
    , m_scale(scale)
    , m_size(size)
    , m_screens(screens)
{
    for (Output *screen : screens) {
        connect(screen, &QObject::destroyed, this, [this, screen] {
            m_screens.removeOne(screen);
            stop();
        });
        connect(screen, &Output::enabledChanged, this, &AreaSource::stop);
        connect(screen, &Output::geometryChanged, this, &AreaSource::stop);
    }
}

/* Its size and place are fixed. The program that shares can ask again. */
void AreaSource::stop()
{
    m_active = false;
    Q_EMIT closed();
}

QSize AreaSource::size() const
{
    return m_size;
}

qreal AreaSource::scale() const
{
    return m_scale;
}

uint AreaSource::refreshRate() const
{
    uint fastest = 0;
    for (const Output *screen : m_screens) {
        fastest = std::max<uint>(fastest, screen->refreshRate());
    }
    return fastest;
}

void AreaSource::resume()
{
    if (m_active) {
        return;
    }
    m_picture = QImage(m_size, QImage::Format_RGB32);
    m_picture.fill(Qt::black);
    m_active = true;
    effects->addRepaint(m_area);
}

void AreaSource::pause()
{
    m_active = false;
    m_picture = QImage();
}

bool AreaSource::isActive() const
{
    return m_active;
}

void AreaSource::render(QImage *target)
{
    QPainter painter(target);
    painter.setCompositionMode(QPainter::CompositionMode_Source);
    painter.drawImage(0, 0, m_picture);
}

void AreaSource::painted(const QImage &picture, const RenderViewport &viewport, const QRegion &region, Output *screen)
{
    if (!m_active || !m_screens.contains(screen)) {
        return;
    }
    QPainter painter(&m_picture);
    painter.setCompositionMode(QPainter::CompositionMode_Source);
    painter.setRenderHint(QPainter::SmoothPixmapTransform);
    painter.scale(m_scale, m_scale);
    painter.translate(-m_area.topLeft());

    const QRect part = m_area & screen->geometry();
    QRegion damage;
    for (const QRect &rect : region & part) {
        // One pixel more on each side, because with a scale such as 125 % the edges are not on whole pixels.
        const QRect wide = rect.adjusted(-1, -1, 1, 1) & part;
        painter.drawImage(QRectF(wide), picture, viewport.mapToRenderTarget(QRectF(wide)));
        damage += QRectF(QPointF(wide.topLeft() - m_area.topLeft()) * m_scale, QSizeF(wide.size()) * m_scale).toAlignedRect();
    }
    painter.end();
    damage &= m_picture.rect();
    if (!damage.isEmpty()) {
        Q_EMIT frame(damage);
    }
}

bool AreaSource::includesCursor(Cursor *cursor) const
{
    return !Cursors::self()->isCursorHidden() && cursor->geometry().intersects(m_area);
}

QPointF AreaSource::origin() const
{
    return m_area.topLeft();
}

WindowSource::WindowSource(Window *window)
    : m_window(window)
{
    // Many small changes in a row make one picture.
    m_changed.setInterval(0);
    m_changed.setSingleShot(true);
    connect(&m_changed, &QTimer::timeout, this, [this] {
        Q_EMIT frame(QRect(QPoint(), size()));
    });
    connect(window, &Window::closed, this, &ScreencastSource::closed);
}

WindowSource::~WindowSource()
{
    pause();
}

QSize WindowSource::size() const
{
    return (m_window->clientGeometry().size() * scale()).toSize();
}

qreal WindowSource::scale() const
{
    return m_window->targetScale();
}

uint WindowSource::refreshRate() const
{
    return m_window->output()->refreshRate();
}

void WindowSource::resume()
{
    if (m_active || !m_window) {
        return;
    }
    m_active = true;
    m_window->refOffscreenRendering(); // it goes on drawing while it is hidden
    connect(m_window, &Window::damaged, &m_changed, qOverload<>(&QTimer::start));
    m_changed.start();
}

void WindowSource::pause()
{
    if (!m_active) {
        return;
    }
    m_active = false;
    m_changed.stop();
    if (m_window) {
        m_window->unrefOffscreenRendering();
        disconnect(m_window, &Window::damaged, &m_changed, nullptr);
    }
}

/* The window is drawn on its own, so nothing in front of it is in the picture. */
void WindowSource::render(QImage *target)
{
    target->fill(Qt::transparent);
    const RenderTarget renderTarget(target);
    const RenderViewport viewport(m_window->clientGeometry(), scale(), renderTarget);
    // An own renderer, because the one of the screen can be in the middle of a picture.
    ItemRendererQPainter renderer;
    renderer.beginFrame(renderTarget, viewport);
    renderer.painter()->setRenderHint(QPainter::SmoothPixmapTransform);
    renderer.renderItem(renderTarget, viewport, m_window->windowItem(), Effect::PAINT_WINDOW_TRANSFORMED | Effect::PAINT_WINDOW_TRANSLUCENT, infiniteRegion(), WindowPaintData());
    renderer.endFrame();
}

bool WindowSource::includesCursor(Cursor *cursor) const
{
    return m_window && !Cursors::self()->isCursorHidden() && m_window->clientGeometry().intersects(cursor->geometry())
        && input()->findToplevel(cursor->pos()) == m_window;
}

QPointF WindowSource::origin() const
{
    return m_window ? m_window->clientGeometry().topLeft() : QPointF();
}

bool ScreencastEffect::supported()
{
    return effects->compositingType() == QPainterCompositing && effects->waylandDisplay();
}

ScreencastEffect::ScreencastEffect()
    : m_interface(new ScreencastV1Interface(effects->waylandDisplay(), this))
{
    connect(m_interface, &ScreencastV1Interface::outputScreencastRequested, this, [this](auto request, OutputInterface *output, auto mode) {
        streamScreen(request, output ? output->handle() : nullptr, mode);
    });
    connect(m_interface, &ScreencastV1Interface::virtualOutputScreencastRequested, this,
            [this](auto request, const QString &name, const QString &description, const QSize &size, double scale, auto mode) {
        Output *screen = kwinApp()->outputBackend()->createVirtualOutput(name, description, size, scale);
        if (screen) {
            connect(request, &ScreencastStreamV1Interface::finished, screen, [screen] {
                kwinApp()->outputBackend()->removeVirtualOutput(screen);
            });
        }
        streamScreen(request, screen, mode);
    });
    connect(m_interface, &ScreencastV1Interface::regionScreencastRequested, this, &ScreencastEffect::streamRegion);
    connect(m_interface, &ScreencastV1Interface::windowScreencastRequested, this, &ScreencastEffect::streamWindow);
}

ScreencastEffect::~ScreencastEffect() = default;

void ScreencastEffect::streamScreen(ScreencastStreamV1Interface *request, Output *screen, ScreencastV1Interface::CursorMode mode)
{
    if (!screen) {
        request->sendFailed(i18n("Could not find output"));
        return;
    }
    auto source = std::make_unique<AreaSource>(screen->geometry(), screen->scale(), screen->pixelSize(), QList<Output *>{screen});
    m_areas.append(source.get());
    start(request, std::move(source), screen->name(), mode);
}

void ScreencastEffect::streamRegion(ScreencastStreamV1Interface *request, const QRect &area, qreal scale, ScreencastV1Interface::CursorMode mode)
{
    QList<Output *> screens;
    qreal sharpest = 1;
    const auto all = effects->screens();
    for (Output *screen : all) {
        if (screen->geometry().intersects(area)) {
            screens.append(screen);
            sharpest = std::max(sharpest, screen->scale());
        }
    }
    if (!area.isValid() || screens.isEmpty()) {
        request->sendFailed(i18n("Invalid region"));
        return;
    }
    if (scale <= 0) {
        scale = sharpest;
    }
    auto source = std::make_unique<AreaSource>(area, scale, (QSizeF(area.size()) * scale).toSize(), screens);
    m_areas.append(source.get());
    start(request, std::move(source), QStringLiteral("region"), mode);
}

void ScreencastEffect::streamWindow(ScreencastStreamV1Interface *request, const QString &id, ScreencastV1Interface::CursorMode mode)
{
    Window *window = workspace()->findWindow(QUuid(id));
    if (!window) {
        request->sendFailed(i18n("Could not find window id %1", id));
        return;
    }
    start(request, std::make_unique<WindowSource>(window), window->desktopFileName(), mode);
}

void ScreencastEffect::start(ScreencastStreamV1Interface *request, std::unique_ptr<ScreencastSource> source, const QString &name, ScreencastV1Interface::CursorMode mode)
{
    m_areas.removeIf([](const auto &area) {
        return !area;
    });
    auto stream = new ScreencastStream(std::move(source), connection(), mode, this);
    stream->setObjectName(name);
    connect(request, &ScreencastStreamV1Interface::finished, stream, &ScreencastStream::close);
    connect(stream, &ScreencastStream::closed, request, &ScreencastStreamV1Interface::sendClosed);
    connect(stream, &ScreencastStream::closed, stream, &QObject::deleteLater);
    connect(stream, &ScreencastStream::ready, request, &ScreencastStreamV1Interface::sendCreated);
    if (!stream->start()) {
        request->sendFailed(stream->error());
        delete stream;
    }
}

/* When the sound service is started again, PipeWire is a new one. */
std::shared_ptr<PipeWireCore> ScreencastEffect::connection()
{
    if (!m_connection || !m_connection->isValid()) {
        m_connection = std::make_shared<PipeWireCore>();
        m_connection->init();
    }
    return m_connection;
}

void ScreencastEffect::paintScreen(const RenderTarget &renderTarget, const RenderViewport &viewport, int mask, const QRegion &region, Output *screen)
{
    effects->paintScreen(renderTarget, viewport, mask, region, screen);

    const QImage *painted = renderTarget.image();
    if (!painted) {
        return;
    }
    // The buffer of the screen has no transparency, but its unused bytes can be anything.
    const QImage opaque(painted->constBits(), painted->width(), painted->height(), painted->bytesPerLine(), QImage::Format_RGB32);
    const auto areas = m_areas;
    for (const auto &area : areas) {
        if (area) {
            area->painted(opaque, viewport, region, screen);
        }
    }
}

bool ScreencastEffect::isActive() const
{
    return std::ranges::any_of(m_areas, [](const auto &area) {
        return area && area->isActive();
    });
}

int ScreencastEffect::requestedEffectChainPosition() const
{
    return 0; // first in the chain, so everything is painted when it takes the picture
}

KWIN_EFFECT_FACTORY_SUPPORTED(ScreencastEffect, "metadata.json", return ScreencastEffect::supported();)

} // namespace KWin

#include "screencast.moc"
#include "moc_screencast.cpp"
