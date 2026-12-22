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

#include <QFile>
#include <QFontInfo>
#include <QHash>
#include <QPainter>
#include <QPainterPath>

using namespace KDecoration3;

namespace
{
constexpr qreal Line = 1;

QColor mix(const QColor &a, const QColor &b, qreal t)
{
    return QColor::fromRgbF(a.redF() + (b.redF() - a.redF()) * t,
                            a.greenF() + (b.greenF() - a.greenF()) * t,
                            a.blueF() + (b.blueF() - a.blueF()) * t);
}

// Sizes in the header, as shares of the title font.
struct Sizes {
    explicit Sizes(const DecorationSettings &settings)
        : font(QFontInfo(settings.font()).pixelSize())
    {
    }
    const qreal font;
    const qreal header = qRound(font * 2.6);
    const qreal icon = qRound(font * 1.22);
    const qreal edge = qRound(font * 1.1);   // free space left of the icon and right of the title
    const qreal gap = qRound(font * 0.6);
    const qreal slant = qRound(font * 1.36);
};

// The line drawing for a program in the given color, or an empty picture where there is none.
// A program can name its own icon, so the name must not lead to another folder.
QPixmap lineIcon(const QString &name, const QColor &color, qreal size, qreal scale)
{
    static QHash<QString, QPixmap> drawn;
    if (name.isEmpty() || name.contains(QLatin1Char('/'))) {
        return {};
    }
    const QString key = QStringLiteral("%1 %2 %3 %4").arg(name, color.name()).arg(size).arg(scale);
    if (const auto known = drawn.constFind(key); known != drawn.constEnd()) {
        return *known;
    }
    const QString file = QStringLiteral("/usr/share/valcon/lines/app/%1.svg").arg(name);
    QPixmap picture;
    if (QFile::exists(file)) {
        picture = QIcon(file).pixmap(QSizeF(size, size).toSize(), scale);
        QPainter p(&picture);
        p.setCompositionMode(QPainter::CompositionMode_SourceIn);
        p.fillRect(QRectF(0, 0, size, size), color);
    }
    if (drawn.size() > 200) {
        drawn.clear();
    }
    drawn.insert(key, picture);
    return picture;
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
        const Sizes sizes(*deco->settings());
        if (type() == DecorationButtonType::Menu) {
            const QIcon icon = deco->window()->icon();
            const QRectF place(cell.right() - sizes.icon, cell.center().y() - sizes.icon / 2, sizes.icon, sizes.icon);
            const QPixmap line = lineIcon(icon.name(), deco->tabTextColor(), sizes.icon, p->device()->devicePixelRatioF());
            if (line.isNull()) {
                icon.paint(p, place.toRect());
            } else {
                p->drawPixmap(place.topLeft(), line);
            }
            return;
        }

        // Buttons at the left stand on the tab.
        const bool onTab = cell.center().x() < deco->size().width() / 2;
        const QColor back = onTab ? deco->tabColor() : deco->headerColor();
        const QColor text = onTab ? deco->tabTextColor() : deco->textColor();
        const bool close = type() == DecorationButtonType::Close;
        QColor glyph = text;
        p->save();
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

        // Drawn on a grid of 24 by 24, like the icons.
        p->setRenderHint(QPainter::Antialiasing);
        p->translate(cell.center());
        p->scale(sizes.icon / 24, sizes.icon / 24);
        p->setPen(QPen(glyph, 1.7, Qt::SolidLine, Qt::SquareCap, Qt::MiterJoin));
        p->setBrush(Qt::NoBrush);
        const QPolygonF down{QPointF(-6, -3), QPointF(0, 3), QPointF(6, -3)};
        const QPolygonF up{QPointF(-6, 3), QPointF(0, -3), QPointF(6, 3)};
        switch (type()) {
        case DecorationButtonType::Close:
            p->drawLine(QPointF(-6, -6), QPointF(6, 6));
            p->drawLine(QPointF(-6, 6), QPointF(6, -6));
            break;
        case DecorationButtonType::Minimize:
            p->drawLine(QPointF(-6.5, 0), QPointF(6.5, 0));
            break;
        case DecorationButtonType::Maximize:
            if (isChecked()) {
                p->drawRect(QRectF(-6.5, -3.5, 10, 10));
                p->drawPolyline(QPolygonF{QPointF(-2.5, -6.5), QPointF(6.5, -6.5), QPointF(6.5, 2.5)});
            } else {
                p->drawRect(QRectF(-6.5, -6.5, 13, 13));
            }
            break;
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
    const Sizes sizes(*settings());
    const bool max = window()->isMaximized();
    const qreal side = max || settings()->borderSize() == BorderSize::None ? 0 : Line;
    const qreal width = window()->width() + 2 * side;
    setBorders(QMarginsF(side, sizes.header, side, max ? 0 : Line));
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
    const Sizes sizes(*settings());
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
        QPainterPath tab;
        tab.addPolygon(QPolygonF{QPointF(0, 0), QPointF(end, 0), QPointF(end + sizes.slant, header.height()), QPointF(0, header.height()), QPointF(0, 0)});
        p->setRenderHint(QPainter::Antialiasing);
        p->fillPath(tab, tabColor());
        p->setRenderHint(QPainter::Antialiasing, false);
        p->setFont(settings()->font());
        p->setPen(tabTextColor());
        p->drawText(QRectF(start, 0, end - start, header.height()), Qt::AlignVCenter | Qt::AlignLeft | Qt::TextSingleLine, caption);
    }

    m_left->paint(p, repaintRegion);
    m_right->paint(p, repaintRegion);

    if (!w->isMaximized()) {
        const QColor line = w->isActive() ? accent() : mix(window, w->palette().color(QPalette::Active, QPalette::WindowText), 0.125);
        p->fillRect(QRectF(0, 0, frame.width(), Line), line);
        p->fillRect(QRectF(0, frame.height() - Line, frame.width(), Line), line);
        p->fillRect(QRectF(0, 0, Line, frame.height()), line);
        p->fillRect(QRectF(frame.width() - Line, 0, Line, frame.height()), line);
    }
    p->restore();
}

K_PLUGIN_CLASS_WITH_JSON(ValconDecoration, "valcon.json")

#include "decoration.moc"
