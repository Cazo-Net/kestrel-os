// Valcon window decoration: a flat title bar in the colour scheme's own colours, rounded
// corners, a thin outline and a soft shadow. All colours come from the active colour
// scheme, so every Valcon theme gets matching windows.
#include <KDecoration3/DecoratedWindow>
#include <KDecoration3/Decoration>
#include <KDecoration3/DecorationButton>
#include <KDecoration3/DecorationButtonGroup>
#include <KDecoration3/DecorationSettings>
#include <KDecoration3/DecorationShadow>
#include <KPluginFactory>

#include <QPainter>
#include <QPainterPath>
#include <QVariantAnimation>

using namespace KDecoration3;

namespace
{
constexpr qreal Radius = 10;
constexpr qreal Outline = 1;
// The window's own content has square corners. A bottom edge this deep keeps them inside
// the rounded frame, so nothing has to be clipped.
constexpr qreal BottomEdge = 5;
constexpr int ShadowSize = 36;
constexpr int ShadowOffset = 10;

QColor mix(const QColor &a, const QColor &b, qreal t)
{
    return QColor::fromRgbF(a.redF() + (b.redF() - a.redF()) * t,
                            a.greenF() + (b.greenF() - a.greenF()) * t,
                            a.blueF() + (b.blueF() - a.blueF()) * t);
}
}

class ValconDecoration : public Decoration
{
    Q_OBJECT
public:
    explicit ValconDecoration(QObject *parent = nullptr, const QVariantList &args = {})
        : Decoration(parent, args)
    {
    }

    bool init() override;
    void paint(QPainter *painter, const QRectF &repaintRegion) override;

    // The title bar and its buttons grow with the title font.
    static qreal buttonSize(const DecorationSettings *settings)
    {
        return qRound(settings->fontMetrics().height() * 1.75);
    }

    QColor titleColor() const
    {
        return window()->color(window()->isActive() ? ColorGroup::Active : ColorGroup::Inactive, ColorRole::TitleBar);
    }
    QColor textColor() const
    {
        return window()->color(window()->isActive() ? ColorGroup::Active : ColorGroup::Inactive, ColorRole::Foreground);
    }

private:
    void updateGeometry();
    void updateButtons();
    void updateShadow();
    bool square() const
    {
        return window()->isMaximized();
    }

    DecorationButtonGroup *m_left = nullptr;
    DecorationButtonGroup *m_right = nullptr;
};

class ValconButton : public DecorationButton
{
    Q_OBJECT
public:
    ValconButton(DecorationButtonType type, Decoration *decoration, QObject *parent)
        : DecorationButton(type, decoration, parent)
    {
        const qreal side = ValconDecoration::buttonSize(decoration->settings().get());
        setGeometry(QRectF(0, 0, side, side));

        m_hover.setDuration(120);
        m_hover.setStartValue(0.0);
        m_hover.setEndValue(1.0);
        m_hover.setEasingCurve(QEasingCurve::OutCubic);
        connect(&m_hover, &QVariantAnimation::valueChanged, this, [this] {
            update();
        });
        connect(this, &DecorationButton::hoveredChanged, this, [this](bool hovered) {
            m_hover.setDirection(hovered ? QAbstractAnimation::Forward : QAbstractAnimation::Backward);
            if (m_hover.state() != QAbstractAnimation::Running) {
                m_hover.start();
            }
        });

        const auto w = decoration->window();
        switch (type) {
        case DecorationButtonType::Close:
            setVisible(w->isCloseable());
            connect(w, &DecoratedWindow::closeableChanged, this, &DecorationButton::setVisible);
            break;
        case DecorationButtonType::Maximize:
            setVisible(w->isMaximizeable());
            connect(w, &DecoratedWindow::maximizeableChanged, this, &DecorationButton::setVisible);
            break;
        case DecorationButtonType::Minimize:
            setVisible(w->isMinimizeable());
            connect(w, &DecoratedWindow::minimizeableChanged, this, &DecorationButton::setVisible);
            break;
        case DecorationButtonType::ContextHelp:
            setVisible(w->providesContextHelp());
            connect(w, &DecoratedWindow::providesContextHelpChanged, this, &DecorationButton::setVisible);
            break;
        case DecorationButtonType::Menu:
            connect(w, &DecoratedWindow::iconChanged, this, [this] {
                update();
            });
            break;
        default:
            break;
        }
    }

    static DecorationButton *create(DecorationButtonType type, Decoration *decoration, QObject *parent)
    {
        switch (type) {
        case DecorationButtonType::ApplicationMenu: // shown in the top bar instead
        case DecorationButtonType::Custom:
        case DecorationButtonType::Spacer:
            return nullptr;
        default:
            return new ValconButton(type, decoration, parent);
        }
    }

    void paint(QPainter *p, const QRectF &) override
    {
        const auto deco = qobject_cast<ValconDecoration *>(decoration());
        if (!deco || !isVisible()) {
            return;
        }
        const QRectF g = geometry();
        const qreal side = qMin(g.width(), g.height());
        const QPointF c = g.center();

        p->save();
        p->setRenderHint(QPainter::Antialiasing);
        if (type() == DecorationButtonType::Menu) {
            const qreal icon = qRound(side * 0.78);
            deco->window()->icon().paint(p, QRectF(c.x() - icon / 2, c.y() - icon / 2, icon, icon).toRect());
            p->restore();
            return;
        }

        const QColor text = deco->textColor();
        const QColor bar = deco->titleColor();
        QColor glyph = text;
        const qreal hover = m_hover.state() == QAbstractAnimation::Running ? m_hover.currentValue().toReal() : (isHovered() ? 1.0 : 0.0);
        const bool close = type() == DecorationButtonType::Close;
        const bool on = isChecked() && type() != DecorationButtonType::Maximize;
        const qreal strength = isPressed() ? 1.0 : on ? 0.8 : hover;
        if (strength > 0) {
            QColor back = close ? QColor(0xe0, 0x4f, 0x3f) : text;
            back.setAlphaF(strength * (close ? 0.9 : isPressed() ? 0.26 : 0.14));
            p->setPen(Qt::NoPen);
            p->setBrush(back);
            p->drawEllipse(c, side * 0.44, side * 0.44);
            if (close) {
                glyph = mix(text, Qt::white, strength);
            }
        }
        if (!isEnabled()) {
            glyph = mix(glyph, bar, 0.6);
        }

        // Glyphs are drawn on a 10 by 10 grid around the centre.
        p->translate(c);
        p->scale(side / 24, side / 24);
        QPen pen(glyph, 1.5, Qt::SolidLine, Qt::RoundCap, Qt::RoundJoin);
        p->setPen(pen);
        p->setBrush(Qt::NoBrush);
        const QPolygonF down{QPointF(-5, -2.5), QPointF(0, 2.5), QPointF(5, -2.5)};
        const QPolygonF up{QPointF(-5, 2.5), QPointF(0, -2.5), QPointF(5, 2.5)};
        switch (type()) {
        case DecorationButtonType::Close:
            p->drawLine(QPointF(-4.5, -4.5), QPointF(4.5, 4.5));
            p->drawLine(QPointF(-4.5, 4.5), QPointF(4.5, -4.5));
            break;
        case DecorationButtonType::Minimize:
            p->drawPolyline(down);
            break;
        case DecorationButtonType::Maximize:
            if (isChecked()) {
                p->drawPolygon(QPolygonF{QPointF(-5, 0), QPointF(0, -5), QPointF(5, 0), QPointF(0, 5)});
            } else {
                p->drawPolyline(up);
            }
            break;
        case DecorationButtonType::OnAllDesktops:
            p->setBrush(isChecked() ? QBrush(glyph) : QBrush(Qt::NoBrush));
            p->drawEllipse(QPointF(0, 0), 3.5, 3.5);
            break;
        case DecorationButtonType::KeepAbove:
            p->drawPolyline(up.translated(0, -2.5));
            p->drawPolyline(up.translated(0, 2.5));
            break;
        case DecorationButtonType::KeepBelow:
            p->drawPolyline(down.translated(0, -2.5));
            p->drawPolyline(down.translated(0, 2.5));
            break;
        case DecorationButtonType::Shade:
            p->drawLine(QPointF(-5, -4), QPointF(5, -4));
            p->drawPolyline((isChecked() ? down : up).translated(0, 2));
            break;
        case DecorationButtonType::ContextHelp: {
            QPainterPath q(QPointF(-3, -2.5));
            q.cubicTo(-3, -7, 3.5, -6.5, 3, -2.5);
            q.cubicTo(2.7, -0.5, 0, 0, 0, 2.2);
            p->drawPath(q);
            p->drawPoint(QPointF(0, 5.5));
            break;
        }
        default:
            break;
        }
        p->restore();
    }

private:
    QVariantAnimation m_hover;
};

bool ValconDecoration::init()
{
    const auto w = window();
    const auto s = settings();

    m_left = new DecorationButtonGroup(DecorationButtonGroup::Position::Left, this, &ValconButton::create);
    m_right = new DecorationButtonGroup(DecorationButtonGroup::Position::Right, this, &ValconButton::create);

    const auto geometry = [this] {
        updateGeometry();
        update();
    };
    const auto repaint = [this] {
        update();
    };
    connect(w, &DecoratedWindow::widthChanged, this, geometry);
    connect(w, &DecoratedWindow::maximizedChanged, this, geometry);
    connect(w, &DecoratedWindow::adjacentScreenEdgesChanged, this, geometry);
    // New borders count a moment after they are set. When KWin replaces the frame of an open window
    // nothing else follows, and the buttons would stay where they were without a title bar.
    connect(this, &Decoration::bordersChanged, this, [this] {
        updateButtons();
        update();
    });
    connect(w, &DecoratedWindow::captionChanged, this, repaint);
    connect(w, &DecoratedWindow::paletteChanged, this, repaint);
    connect(w, &DecoratedWindow::activeChanged, this, [this] {
        updateShadow();
        update();
    });
    connect(s.get(), &DecorationSettings::fontChanged, this, geometry);
    connect(s.get(), &DecorationSettings::spacingChanged, this, geometry);
    connect(s.get(), &DecorationSettings::borderSizeChanged, this, geometry);
    connect(s.get(), &DecorationSettings::decorationButtonsLeftChanged, this, geometry);
    connect(s.get(), &DecorationSettings::decorationButtonsRightChanged, this, geometry);

    updateGeometry();
    updateShadow();
    return true;
}

void ValconDecoration::updateGeometry()
{
    const auto w = window();
    const auto s = settings();
    const qreal unit = s->gridUnit();
    const qreal height = qRound(s->fontMetrics().height() * 2.15);

    const bool max = square();
    const bool plain = s->borderSize() == BorderSize::None;
    setBorders(QMarginsF(max || plain ? 0 : Outline, height, max || plain ? 0 : Outline, max ? 0 : plain ? Outline : BottomEdge));
    // Easier to grab than the visible edge.
    const qreal grab = max ? 0 : unit;
    setResizeOnlyBorders(QMarginsF(grab, max ? 0 : unit / 2, grab, grab));
    setTitleBar(QRectF(0, 0, w->width() + borderLeft() + borderRight(), height));
    setOpaque(max);
    updateButtons();
}

void ValconDecoration::updateButtons()
{
    const qreal unit = settings()->gridUnit();
    const qreal width = size().width();
    const qreal bar = borderTop();
    const qreal side = buttonSize(settings().get());
    for (auto group : {m_left, m_right}) {
        const auto buttons = group->buttons();
        for (auto button : buttons) {
            button->setGeometry(QRectF(QPointF(0, 0), QSizeF(side, side)));
        }
        group->setSpacing(unit / 2);
    }
    const qreal y = (bar - side) / 2;
    m_left->setPos(QPointF(unit * 1.2, y));
    m_right->setPos(QPointF(width - m_right->geometry().width() - unit * 1.2, y));
}

void ValconDecoration::paint(QPainter *p, const QRectF &repaintRegion)
{
    const auto w = window();
    const QRectF frame(QPointF(0, 0), size());
    const QColor bar = titleColor();
    const QColor text = textColor();
    const qreal radius = square() ? 0 : Radius;

    p->save();
    p->setRenderHint(QPainter::Antialiasing);

    // Frame. The bottom edge continues the window's own background.
    QPainterPath shape;
    shape.addRoundedRect(frame, radius, radius);
    p->setPen(Qt::NoPen);
    p->fillPath(shape, w->color(ColorGroup::Active, ColorRole::Frame).alpha() ? bar : w->palette().color(QPalette::Window));

    // A hint of light along the top of the title bar.
    p->save();
    p->setClipRect(QRectF(0, 0, frame.width(), borderTop()), Qt::IntersectClip);
    QLinearGradient sheen(0, 0, 0, borderTop());
    sheen.setColorAt(0, mix(bar, text, w->isActive() ? 0.035 : 0.0));
    sheen.setColorAt(1, bar);
    p->fillPath(shape, sheen);
    p->restore();

    if (!w->isShaded()) {
        p->fillRect(QRectF(0, borderTop() - 1, frame.width(), 1), mix(bar, text, 0.08));
    }
    if (!square()) {
        p->setBrush(Qt::NoBrush);
        p->setPen(QPen(mix(bar, text, w->isActive() ? 0.30 : 0.16), 1));
        p->drawRoundedRect(frame.adjusted(0.5, 0.5, -0.5, -0.5), radius - 0.5, radius - 0.5);
    }

    // Caption: centred in the window, or between the buttons when there is no room.
    const qreal unit = settings()->gridUnit();
    const qreal from = m_left->geometry().right() + unit;
    const qreal to = m_right->geometry().left() - unit;
    if (to > from) {
        const QFontMetricsF metrics(settings()->font());
        const QString caption = metrics.elidedText(w->caption(), Qt::ElideMiddle, to - from);
        const qreal width = metrics.horizontalAdvance(caption);
        const qreal x = qBound(from, (frame.width() - width) / 2, qMax(from, to - width));
        p->setFont(settings()->font());
        p->setPen(text);
        p->drawText(QRectF(x, 0, width + 1, borderTop()), Qt::AlignVCenter | Qt::AlignLeft | Qt::TextSingleLine, caption);
    }
    p->restore();

    m_left->paint(p, repaintRegion);
    m_right->paint(p, repaintRegion);
}

void ValconDecoration::updateShadow()
{
    // One image for all active windows and one for the rest.
    static std::weak_ptr<DecorationShadow> cache[2];
    const bool active = window()->isActive();
    auto shadow = cache[active].lock();
    if (!shadow) {
        const int inner = 2 * int(Radius) + 2;
        const int side = inner + 2 * ShadowSize;
        QImage image(side, side, QImage::Format_ARGB32_Premultiplied);
        image.fill(Qt::transparent);
        QPainter p(&image);
        p.setRenderHint(QPainter::Antialiasing);
        p.setPen(Qt::NoPen);
        // Stacked rounded rectangles give a smooth fall-off without a blur pass.
        const QRectF window(ShadowSize, ShadowSize, inner, inner);
        const qreal strength = active ? 0.55 : 0.32;
        const int reach = ShadowSize - ShadowOffset;
        for (int i = reach; i > 0; --i) {
            const qreal t = 1.0 - qreal(i) / reach;
            p.setBrush(QColor::fromRgbF(0, 0, 0, strength * 2.2 * t * t / reach));
            p.drawRoundedRect(window.adjusted(-i, -i + ShadowOffset * 0.6, i, i + ShadowOffset * 0.6), Radius + i, Radius + i);
        }
        // Nothing under the window itself, so translucent content stays clean.
        p.setCompositionMode(QPainter::CompositionMode_DestinationOut);
        p.setBrush(Qt::black);
        p.drawRoundedRect(window, Radius, Radius);
        p.end();

        shadow = std::make_shared<DecorationShadow>();
        shadow->setPadding(QMarginsF(ShadowSize, ShadowSize, ShadowSize, ShadowSize));
        shadow->setInnerShadowRect(QRectF(side / 2 - 1, side / 2 - 1, 2, 2));
        shadow->setShadow(image);
        cache[active] = shadow;
    }
    setShadow(shadow);
}

K_PLUGIN_CLASS_WITH_JSON(ValconDecoration, "valcon.json")

#include "decoration.moc"
