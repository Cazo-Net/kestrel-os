// Valcon window frame: a header that holds the program's icon and the title in a slanted tab,
// square corners and a line around the window. The active window carries the accent color.
//
// There is no shadow and nothing see-through, so that a moving window costs little on a computer
// without a graphics card. All colors come from the active color scheme.
#include <KDecoration3/DecoratedWindow>
#include <KDecoration3/Decoration>
#include <KDecoration3/DecorationButton>
#include <KDecoration3/DecorationButtonGroup>
#include <KDecoration3/DecorationSettings>
#include <KPluginFactory>

#include "../frame/frame.h"

using namespace KDecoration3;
using Frame::mix;
using Frame::Sizes;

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

    QColor headerColor() const
    {
        return window()->color(window()->isActive() ? ColorGroup::Active : ColorGroup::Inactive, ColorRole::TitleBar);
    }
    QColor textColor() const
    {
        return window()->color(window()->isActive() ? ColorGroup::Active : ColorGroup::Inactive, ColorRole::Foreground);
    }
    QColor accent() const
    {
        return window()->palette().color(QPalette::Active, QPalette::Highlight);
    }
    QColor tabColor() const
    {
        return window()->isActive() ? accent() : mix(headerColor(), window()->palette().color(QPalette::WindowText), 0.055);
    }
    QColor tabTextColor() const
    {
        return window()->isActive() ? window()->palette().color(QPalette::Active, QPalette::HighlightedText) : textColor();
    }

private:
    void updateGeometry();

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
        case DecorationButtonType::ApplicationMenu:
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
        const QRectF cell = geometry();
        const Sizes sizes(deco->settings()->font());
        if (type() == DecorationButtonType::Menu) {
            Frame::icon(p, deco->window()->icon(), QRectF(cell.right() - sizes.icon, cell.center().y() - sizes.icon / 2, sizes.icon, sizes.icon), deco->tabTextColor());
            return;
        }

        // Buttons at the left stand on the tab.
        const bool onTab = cell.center().x() < deco->size().width() / 2;
        const QColor back = onTab ? deco->tabColor() : deco->headerColor();
        const QColor text = onTab ? deco->tabTextColor() : deco->textColor();
        const bool close = type() == DecorationButtonType::Close;
        QColor glyph = text;
        if (isHovered() || isPressed()) {
            const QColor strong = close ? deco->window()->color(ColorGroup::Warning, ColorRole::Foreground) : mix(back, text, isPressed() ? 0.28 : 0.16);
            p->fillRect(cell, strong);
            if (close) {
                glyph = back;
            }
        } else if (isChecked() && type() != DecorationButtonType::Maximize) {
            p->fillRect(cell, mix(back, text, 0.16));
        }
        if (!isEnabled()) {
            glyph = mix(glyph, back, 0.6);
        }

        using Frame::Sign;
        switch (type()) {
        case DecorationButtonType::Close:
            return Frame::sign(p, Sign::Close, cell.center(), sizes, glyph);
        case DecorationButtonType::Minimize:
            return Frame::sign(p, Sign::Minimize, cell.center(), sizes, glyph);
        case DecorationButtonType::Maximize:
            return Frame::sign(p, isChecked() ? Sign::Restore : Sign::Maximize, cell.center(), sizes, glyph);
        default:
            break;
        }

        // The buttons that are not there from the start.
        Frame::beginSign(p, cell.center(), sizes, glyph);
        const QPolygonF down{QPointF(-6, -3), QPointF(0, 3), QPointF(6, -3)};
        const QPolygonF up{QPointF(-6, 3), QPointF(0, -3), QPointF(6, 3)};
        switch (type()) {
        case DecorationButtonType::OnAllDesktops:
            p->setBrush(isChecked() ? QBrush(glyph) : QBrush(Qt::NoBrush));
            p->drawRect(QRectF(-4, -4, 8, 8));
            break;
        case DecorationButtonType::KeepAbove:
            p->drawPolyline(up.translated(0, -3));
            p->drawPolyline(up.translated(0, 4));
            break;
        case DecorationButtonType::KeepBelow:
            p->drawPolyline(down.translated(0, -4));
            p->drawPolyline(down.translated(0, 3));
            break;
        case DecorationButtonType::Shade:
            p->drawLine(QPointF(-6, -5), QPointF(6, -5));
            p->drawPolyline((isChecked() ? down : up).translated(0, 3));
            break;
        case DecorationButtonType::ContextHelp: {
            QPainterPath q(QPointF(-4, -3));
            q.cubicTo(-4, -9, 4.5, -8.5, 4, -3);
            q.cubicTo(3.6, -0.5, 0, 0, 0, 3);
            p->drawPath(q);
            p->drawPoint(QPointF(0, 7.5));
            break;
        }
        default:
            break;
        }
        p->restore();
    }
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
    // A button comes or goes. Its own connection is older than these, so it runs first.
    connect(w, &DecoratedWindow::closeableChanged, this, geometry);
    connect(w, &DecoratedWindow::maximizeableChanged, this, geometry);
    connect(w, &DecoratedWindow::minimizeableChanged, this, geometry);
    connect(w, &DecoratedWindow::providesContextHelpChanged, this, geometry);
    connect(w, &DecoratedWindow::captionChanged, this, repaint);
    connect(w, &DecoratedWindow::paletteChanged, this, repaint);
    connect(w, &DecoratedWindow::activeChanged, this, repaint);
    connect(s.get(), &DecorationSettings::fontChanged, this, geometry);
    connect(s.get(), &DecorationSettings::spacingChanged, this, geometry);
    connect(s.get(), &DecorationSettings::borderSizeChanged, this, geometry);
    connect(s.get(), &DecorationSettings::decorationButtonsLeftChanged, this, geometry);
    connect(s.get(), &DecorationSettings::decorationButtonsRightChanged, this, geometry);

    setOpaque(true);
    updateGeometry();
    return true;
}

// The size of the frame comes from here and not from borderTop() or size(): those still have the
// old values until KWin has taken the new ones over.
void ValconDecoration::updateGeometry()
{
    const Sizes sizes(settings()->font());
    const bool max = window()->isMaximized();
    const qreal side = max || settings()->borderSize() == BorderSize::None ? 0 : Frame::Line;
    const qreal width = window()->width() + 2 * side;
    setBorders(QMarginsF(side, sizes.header, side, max ? 0 : Frame::Line));
    // Easier to grab than the visible line.
    const qreal grab = max ? 0 : settings()->gridUnit();
    setResizeOnlyBorders(QMarginsF(grab, max ? 0 : grab / 2, grab, grab));
    setTitleBar(QRectF(0, 0, width, sizes.header));

    for (auto group : {m_left, m_right}) {
        const auto buttons = group->buttons();
        for (auto button : buttons) {
            const bool menu = button->type() == DecorationButtonType::Menu;
            button->setGeometry(QRectF(0, 0, menu ? sizes.edge + sizes.icon : sizes.header, sizes.header));
        }
        group->setSpacing(0);
    }
    m_left->setPos(QPointF(0, 0));
    m_right->setPos(QPointF(width - m_right->geometry().width(), 0));
}

void ValconDecoration::paint(QPainter *p, const QRectF &repaintRegion)
{
    const auto w = window();
    const Sizes sizes(settings()->font());
    const QRectF frame(QPointF(0, 0), size());
    const QRectF header(0, 0, frame.width(), borderTop());
    const QColor window = w->palette().color(QPalette::Active, QPalette::Window);

    p->save();
    p->fillRect(frame, window);
    p->fillRect(header, headerColor());

    // The tab is as wide as the title, as far as the buttons leave room for it.
    const qreal start = m_left->buttons().isEmpty() ? sizes.edge : m_left->geometry().right() + sizes.gap;
    const qreal room = m_right->geometry().left() - sizes.gap - sizes.slant - sizes.edge - start;
    const QFontMetricsF metrics(settings()->font());
    const QString caption = room > sizes.font ? metrics.elidedText(w->caption(), Qt::ElideMiddle, room) : QString();
    const qreal end = start + metrics.horizontalAdvance(caption) + sizes.edge;
    if (room > 0) {
        Frame::tab(p, 0, end, sizes, header.height(), tabColor());
        p->setFont(settings()->font());
        p->setPen(tabTextColor());
        p->drawText(QRectF(start, 0, end - start, header.height()), Qt::AlignVCenter | Qt::AlignLeft | Qt::TextSingleLine, caption);
    }

    m_left->paint(p, repaintRegion);
    m_right->paint(p, repaintRegion);

    if (!w->isMaximized()) {
        Frame::outline(p, frame, w->isActive() ? accent() : mix(window, w->palette().color(QPalette::Active, QPalette::WindowText), 0.125));
    }
    p->restore();
}

K_PLUGIN_CLASS_WITH_JSON(ValconDecoration, "valcon.json")

#include "decoration.moc"
