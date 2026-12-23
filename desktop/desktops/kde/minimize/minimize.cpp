// The window that flows into its icon in the dock, and out of it again. KWin's effects need 3D. Here
// KWin draws the window once into a picture, and the picture is drawn as it bends: the side near
// the dock leaves first and narrows to the icon, and the rest follows, with light along its edges.
//
// Only the KWin script valcon-minimize loads this, inside KWin.
#include <compositor.h>
#include <core/renderbackend.h>
#include <core/rendertarget.h>
#include <core/renderviewport.h>
#include <effect/effect.h>
#include <effect/globals.h>
#include <scene/itemrenderer.h>
#include <scene/windowitem.h>
#include <scene/workspacescene.h>
#include <window.h>

#include <QCoreApplication>
#include <QEasingCurve>
#include <QPainter>
#include <QPainterPath>
#include <QQmlExtensionPlugin>
#include <QQuickPaintedItem>

class Flow : public QQuickPaintedItem
{
    Q_OBJECT
    Q_PROPERTY(qreal progress MEMBER m_progress WRITE setProgress)     // 0: the whole window, 1: in the icon
    Q_PROPERTY(QRectF from MEMBER m_from)       // the window and the icon, in this item
    Q_PROPERTY(QRectF to MEMBER m_to)
    Q_PROPERTY(QColor light MEMBER m_light)

public:
    explicit Flow(QQuickItem *parent = nullptr)
        : QQuickPaintedItem(parent)
    {
    }

    void setProgress(qreal progress)
    {
        m_progress = progress;
        update();
    }

    /** Draw the window as it is now into the picture. False where that is not possible. */
    Q_INVOKABLE bool take(KWin::Window *window)
    {
        m_picture = {};
        // KWin's inner parts change between versions. With another one than this was built for there is no motion.
        if (!window || !window->windowItem() || QCoreApplication::applicationVersion() != QLatin1String(BUILT_FOR)
            || KWin::Compositor::self()->backend()->compositingType() != KWin::QPainterCompositing) {
            return false;
        }
        const QRectF frame = window->frameGeometry();
        QImage picture(frame.size().toSize(), QImage::Format_ARGB32_Premultiplied);
        if (picture.isNull()) {
            return false;
        }
        picture.fill(Qt::transparent);
        const KWin::RenderTarget target(&picture);
        const KWin::RenderViewport viewport(frame, 1, target);
        const auto renderer = KWin::Compositor::self()->scene()->renderer();
        renderer->beginFrame(target, viewport);
        renderer->renderItem(target, viewport, window->windowItem(), KWin::Effect::PAINT_WINDOW_TRANSFORMED, KWin::infiniteRegion(), KWin::WindowPaintData());
        renderer->endFrame();
        m_picture = picture;
        return true;
    }

    Q_INVOKABLE void drop()
    {
        m_picture = {};
    }

    void paint(QPainter *painter) override
    {
        if (m_picture.isNull()) {
            return;
        }
        // Slices from the far side to the side near the icon. For a dock at a side they stand upright.
        const QPointF way = m_to.center() - m_from.center();
        const bool across = qAbs(way.x()) - m_from.width() / 2 > qAbs(way.y()) - m_from.height() / 2;
        const bool forward = across ? way.x() > 0 : way.y() > 0;
        const auto turned = [across](const QRectF &r) {
            return across ? QRectF(r.y(), r.x(), r.height(), r.width()) : r;
        };
        const QRectF from = turned(m_from), to = turned(m_to);
        const int length = across ? m_picture.width() : m_picture.height(), width = across ? m_picture.height() : m_picture.width();
        static const QEasingCurve ease(QEasingCurve::InOutCubic), narrow(QEasingCurve::InOutSine);
        constexpr int Slices = 180;
        constexpr qreal Lag = .75;      // how far the far side stays behind

        QPolygonF one, other;
        const auto place = [&](int i, qreal &at, qreal &left, qreal &right) {
            const qreal v = qreal(i) / Slices, near = forward ? v : 1 - v;
            const qreal p = qBound(0., m_progress * (1 + Lag) - Lag * (1 - near), 1.);
            const qreal go = ease.valueForProgress(p), thin = narrow.valueForProgress(qMin(1., p * 1.3));
            at = from.top() + from.height() * v + (to.top() + to.height() * v - from.top() - from.height() * v) * go;
            left = from.left() + (to.left() - from.left()) * thin;
            right = from.right() + (to.right() - from.right()) * thin;
        };
        qreal at, left, right;
        place(0, at, left, right);
        for (int i = 0; i < Slices; ++i) {
            one << (across ? QPointF(at, left) : QPointF(left, at));
            other << (across ? QPointF(at, right) : QPointF(right, at));
            qreal next, nextLeft, nextRight;
            place(i + 1, next, nextLeft, nextRight);
            const int start = length * i / Slices, end = length * (i + 1) / Slices;
            const int first = qFloor(at), last = qMax(first + 1, qFloor(next));
            const QRectF slice = turned(QRectF(qRound(left), first, qMax(1, qRound(right) - qRound(left)), last - first));
            painter->drawImage(slice, m_picture, turned(QRectF(0, start, width, qMax(1, end - start))));
            at = next, left = nextLeft, right = nextRight;
        }
        one << (across ? QPointF(at, left) : QPointF(left, at));
        other << (across ? QPointF(at, right) : QPointF(right, at));

        const qreal shine = qSin(qBound(0., m_progress, 1.) * M_PI);
        painter->setRenderHint(QPainter::Antialiasing);
        for (const auto &[wide, strength] : {std::pair(5., .22), std::pair(1.6, .95)}) {
            QColor color = m_light;
            color.setAlphaF(shine * strength);
            painter->setPen(QPen(color, wide));
            painter->drawPolyline(one);
            painter->drawPolyline(other);
        }
    }

private:
    QImage m_picture;
    QRectF m_from, m_to;
    QColor m_light;
    qreal m_progress = 0;
};

class ValconMinimizePlugin : public QQmlExtensionPlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QQmlExtensionInterface_iid)
public:
    void registerTypes(const char *uri) override
    {
        qmlRegisterType<Flow>(uri, 1, 0, "Flow");
    }
};

#include "minimize.moc"
