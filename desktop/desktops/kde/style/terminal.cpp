// The terminal's own window frame. The whole window is one sheet in the color of the terminal: a single
// tab is its title, in the middle as in other windows, and several stand side by side from the left. The
// open one has the mark that open applications have in the bar.
// KWin knows nothing of tabs, so it draws no frame here, and this does all of a frame's work: the
// header with the tabs, "new tab" and the window buttons, moving, resizing and the line around the window.
//
// It finds Konsole's window by its class names. Where they are different, or where the user has put
// the tab bar below the terminal or hidden it, nothing happens and the window keeps KWin's frame.
#include "terminal.h"

#include "../frame/frame.h"

#include <KColorScheme>

#include <QApplication>
#include <QCursor>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QLabel>
#include <QMouseEvent>
#include <QStyleOption>
#include <QTabBar>
#include <QTabWidget>
#include <QTimer>
#include <QWindow>

#include <optional>

using Frame::mix;
using Frame::Sign;
using Frame::Sizes;

namespace
{
constexpr char Owned[] = "_valcon_terminal";

QFont titleFont()
{
    return QApplication::font("QMdiSubWindowTitleBar");
}

QFont tabFont(const QWidget *bar, bool open)
{
    QFont font = bar->font();
    if (!open) {
        font.setWeight(QFont::Normal);
    }
    return font;
}

// The terminal that shows in this window. Its palette has the colors that the user chose for it.
const QWidget *terminal(const QWidget *widget)
{
    const auto all = widget->window()->findChildren<QWidget *>();
    for (const auto each : all) {
        if (each->inherits("Konsole::TerminalDisplay") && each->isVisible()) {
            return each;
        }
    }
    return nullptr;
}

struct Colors {
    explicit Colors(const QWidget *widget)
        : Colors(widget, terminal(widget))
    {
    }
    const bool active;
    const QColor sheet, text, quiet, mark;

private:
    Colors(const QWidget *widget, const QWidget *inside)
        : active(widget->isActiveWindow())
        , sheet(solid((inside ? inside : widget)->palette().color(QPalette::Active, QPalette::Window)))
        , text(solid((inside ? inside : widget)->palette().color(QPalette::Active, QPalette::WindowText)))
        , quiet(mix(sheet, text, .62))
        , mark(KColorScheme(QPalette::Active, KColorScheme::Window).foreground(KColorScheme::ActiveText).color())
    {
    }
    static QColor solid(QColor color)
    {
        color.setAlpha(255);
        return color;
    }
};

// A short line, as below an open application in the bar
void mark(QPainter *p, qreal center, qreal top, const Colors &colors)
{
    p->save();
    p->setRenderHint(QPainter::Antialiasing);
    p->setPen(Qt::NoPen);
    p->setBrush(colors.active ? colors.mark : colors.quiet);
    p->drawRoundedRect(QRectF(qRound(center) - 9, top, 18, 3), 1.5, 1.5);
    p->restore();
}

void moveWindow(QWidget *window)
{
    window->windowHandle()->startSystemMove();
}

void toggleMaximized(QWidget *window)
{
    window->isMaximized() ? window->showNormal() : window->showMaximized();
}

bool framed(const QWidget *window)
{
    return !window->isMaximized() && !window->isFullScreen();
}

// The header behind the tab bar: the free space, "new tab" and the window buttons.
class Header : public QWidget
{
public:
    explicit Header(QTabWidget *tabs)
        : QWidget(tabs)
        , m_tabs(tabs)
    {
        setMouseTracking(true);
        lower();
        show();
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        const Colors colors(this);
        const Sizes sizes(titleFont());
        QPainter p(this);
        // Without a tool bar above, it covers the window's upper corners, and so draws the line around them again.
        if (framed(window()) && mapTo(window(), QPoint()).y() <= Frame::Line) {
            const QRectF frame = QRectF(rect()).adjusted(-Frame::Line, -Frame::Line, Frame::Line, 2 * Frame::Foot);
            p.setRenderHint(QPainter::Antialiasing);
            p.fillPath(Frame::shape(frame, true), colors.sheet);
            Frame::outline(&p, frame, Frame::edge(colors.sheet, colors.text, colors.active));
        } else {
            p.fillRect(rect(), colors.sheet);
        }
        for (const Part part : {NewTab, Minimize, Maximize, Close}) {
            const QRect cell = place(part);
            const bool over = part == m_over, close = part == Close;
            QColor color = colors.active ? colors.text : colors.quiet;
            if (over) {
                Frame::spot(&p, cell, sizes,
                           close ? KColorScheme(QPalette::Active, KColorScheme::Window).foreground(KColorScheme::NegativeText).color()
                                 : mix(colors.sheet, color, m_down == part ? .28 : .16));
                color = close ? colors.sheet : color;
            } else if (part == NewTab) {
                color = colors.quiet;
            }
            Frame::sign(&p,
                        close                 ? Sign::Close
                            : part == NewTab  ? Sign::Plus
                            : part == Minimize ? Sign::Minimize
                            : window()->isMaximized() ? Sign::Restore
                                                      : Sign::Maximize,
                        QRectF(cell).center(), sizes, color);
        }
    }

    void mousePressEvent(QMouseEvent *event) override
    {
        if (event->button() == Qt::LeftButton) {
            m_down = at(event->position().toPoint());
            m_from = event->position().toPoint();
            update();
        }
    }

    void mouseMoveEvent(QMouseEvent *event) override
    {
        const QPoint pos = event->position().toPoint();
        if (event->buttons() & Qt::LeftButton && m_down == Nothing && (pos - m_from).manhattanLength() >= QApplication::startDragDistance()) {
            moveWindow(window());
        }
        hover(at(pos));
    }

    void mouseReleaseEvent(QMouseEvent *event) override
    {
        if (event->button() != Qt::LeftButton) {
            return;
        }
        const Part part = at(event->position().toPoint()) == m_down ? m_down : Nothing;
        m_down = Nothing;
        update();
        switch (part) {
        case NewTab:
            QMetaObject::invokeMethod(m_tabs, "newViewRequest");
            break;
        case Minimize:
            window()->showMinimized();
            break;
        case Maximize:
            toggleMaximized(window());
            break;
        case Close:
            window()->close();
            break;
        case Nothing:
            break;
        }
    }

    void mouseDoubleClickEvent(QMouseEvent *event) override
    {
        if (event->button() == Qt::LeftButton && at(event->position().toPoint()) == Nothing) {
            toggleMaximized(window());
        } else {
            mousePressEvent(event);
        }
    }

    void contextMenuEvent(QContextMenuEvent *event) override
    {
        if (at(event->pos()) != Nothing) {
            return;
        }
        // KWin's menu for the active window: keep above, move to a desk and so on
        auto call = QDBusMessage::createMethodCall(QStringLiteral("org.kde.kglobalaccel"), QStringLiteral("/component/kwin"),
                                                   QStringLiteral("org.kde.kglobalaccel.Component"), QStringLiteral("invokeShortcut"));
        call << QStringLiteral("Window Operations Menu");
        QDBusConnection::sessionBus().asyncCall(call);
    }

    void leaveEvent(QEvent *) override
    {
        hover(Nothing);
    }

private:
    enum Part { Nothing, NewTab, Minimize, Maximize, Close };

    QRect place(Part part) const
    {
        const int size = height();
        switch (part) {
        case NewTab:
            return QRect(width() - 4 * size, 0, size, size);
        case Minimize:
            return QRect(width() - 3 * size, 0, size, size);
        case Maximize:
            return QRect(width() - 2 * size, 0, size, size);
        case Close:
            return QRect(width() - size, 0, size, size);
        case Nothing:
            break;
        }
        return {};
    }

    Part at(const QPoint &pos) const
    {
        for (const Part part : {Close, Maximize, Minimize, NewTab}) {
            if (place(part).contains(pos)) {
                return part;
            }
        }
        return Nothing;
    }

    void hover(Part part)
    {
        if (part != m_over) {
            m_over = part;
            update();
        }
    }

    QTabWidget *const m_tabs;
    Part m_over = Nothing, m_down = Nothing;
    QPoint m_from;
};

// An edge or a corner of the window, to pull it larger.
class Grip : public QWidget
{
public:
    Grip(QWidget *window, Qt::Edges edges)
        : QWidget(window)
        , m_edges(edges)
    {
        const bool across = edges == Qt::LeftEdge || edges == Qt::RightEdge, along = edges == Qt::TopEdge || edges == Qt::BottomEdge;
        const bool falling = edges == (Qt::TopEdge | Qt::LeftEdge) || edges == (Qt::BottomEdge | Qt::RightEdge);
        setCursor(across ? Qt::SizeHorCursor : along ? Qt::SizeVerCursor : falling ? Qt::SizeFDiagCursor : Qt::SizeBDiagCursor);
    }

    void place()
    {
        constexpr int side = 5, corner = 9;
        const QWidget *window = parentWidget();
        const int w = window->width(), h = window->height();
        const bool left = m_edges & Qt::LeftEdge, right = m_edges & Qt::RightEdge, top = m_edges & Qt::TopEdge, bottom = m_edges & Qt::BottomEdge;
        if (left || right) {
            const int size = top || bottom ? corner : side;
            setGeometry(right ? w - size : 0, bottom ? h - corner : top ? 0 : corner, size, top || bottom ? corner : h - 2 * corner);
        } else {
            setGeometry(corner, bottom ? h - side : 0, w - 2 * corner, side);
        }
        setVisible(framed(window));
        raise();
    }

protected:
    void mousePressEvent(QMouseEvent *event) override
    {
        if (event->button() == Qt::LeftButton) {
            window()->windowHandle()->startSystemResize(m_edges);
        }
    }

private:
    const Qt::Edges m_edges;
};

class TerminalFrame : public QObject
{
public:
    TerminalFrame(QWidget *window, QTabWidget *tabs)
        : QObject(window)
        , m_window(window)
        , m_tabs(tabs)
        , m_bar(tabs->tabBar())
        , m_header(new Header(tabs))
        , m_closable(m_bar->tabsClosable())
    {
        tabs->setProperty(Owned, true);
        m_bar->setProperty(Owned, true);
        m_bar->setFont(titleFont());
        for (const auto edges : {Qt::Edges(Qt::LeftEdge), Qt::Edges(Qt::RightEdge), Qt::Edges(Qt::TopEdge), Qt::Edges(Qt::BottomEdge),
                                 Qt::TopEdge | Qt::LeftEdge, Qt::TopEdge | Qt::RightEdge, Qt::BottomEdge | Qt::LeftEdge, Qt::BottomEdge | Qt::RightEdge}) {
            m_grips << new Grip(window, edges);
        }
        window->installEventFilter(this);
        tabs->installEventFilter(this);
        m_bar->installEventFilter(this);
        place();
    }

    bool eventFilter(QObject *watched, QEvent *event) override
    {
        if (watched == m_window) {
            windowEvent(event);
        } else if (watched == m_tabs) {
            if (event->type() == QEvent::Resize) {
                place();
            }
        } else if (watched == m_bar) {
            return barEvent(event);
        }
        return false;
    }

private:
    void place()
    {
        const int line = framed(m_window) ? int(Frame::Line) : 0;
        if (const QMargins margins(line, line, line, line ? int(Frame::Foot) : 0); m_window->contentsMargins() != margins) {
            m_window->setContentsMargins(margins);
        }
        m_header->setGeometry(0, 0, m_tabs->width(), height());
        for (const auto grip : std::as_const(m_grips)) {
            grip->place();
        }
    }

    // As high as KWin's header, which holds the line at its upper edge.
    int height() const
    {
        return int(Sizes(titleFont()).header - Frame::Line);
    }

    void windowEvent(QEvent *event)
    {
        switch (event->type()) {
        case QEvent::Show:
            // KWin leaves a window alone that says it has no frame. This is the last moment to say it,
            // because Konsole sets its flags again before that. The widget keeps its own flags, or
            // Konsole would take the difference for a change of its settings.
            m_window->windowHandle()->setFlag(Qt::FramelessWindowHint);
            break;
        case QEvent::Resize:
        case QEvent::WindowStateChange:
            place();
            break;
        case QEvent::WindowActivate:
        case QEvent::WindowDeactivate:
            m_window->update();
            m_header->update();
            m_bar->update();
            break;
        case QEvent::Paint:
            if (framed(m_window)) {
                const Colors colors(m_window);
                QPainter p(m_window);
                p.setRenderHint(QPainter::Antialiasing);
                // The style has filled the window. Its corners become see-through again.
                QPainterPath corners;
                corners.addRect(m_window->rect());
                p.setCompositionMode(QPainter::CompositionMode_Clear);
                p.fillPath(corners.subtracted(Frame::shape(m_window->rect(), true)), Qt::black);
                p.setCompositionMode(QPainter::CompositionMode_SourceOver);
                p.fillPath(Frame::shape(m_window->rect(), true), colors.sheet);
                Frame::outline(&p, m_window->rect(), Frame::edge(colors.sheet, colors.text, colors.active));
            }
            break;
        default:
            break;
        }
    }

    // A single tab is what a title is in other windows: drag it to move the window.
    bool barEvent(QEvent *event)
    {
        const auto mouse = event->isInputEvent() ? dynamic_cast<QMouseEvent *>(event) : nullptr;
        const QPoint pos = mouse ? mouse->position().toPoint() : QPoint();
        const bool title = mouse && (m_bar->count() == 1 || m_bar->tabAt(pos) < 0);
        switch (event->type()) {
        case QEvent::MouseButtonPress:
            if (title && mouse->button() == Qt::LeftButton) {
                m_from = pos;
                return true;
            }
            break;
        case QEvent::MouseMove:
            if (m_from) {
                if (mouse->buttons() & Qt::LeftButton && (pos - *m_from).manhattanLength() >= QApplication::startDragDistance()) {
                    m_from.reset();
                    moveWindow(m_window);
                }
                return true;
            }
            break;
        case QEvent::MouseButtonRelease:
            if (m_from && mouse->button() == Qt::LeftButton) {
                m_from.reset();
                return true;
            }
            break;
        case QEvent::MouseButtonDblClick:
            if (title && mouse->button() == Qt::LeftButton) {
                toggleMaximized(m_window);
                return true;
            }
            break;
        case QEvent::Resize:
        case QEvent::Move:
        case QEvent::Show:
        case QEvent::Hide:
            // The only tab closes with the window, so it needs no button of its own.
            QTimer::singleShot(0, m_bar, [bar = m_bar, closable = m_closable] {
                bar->setTabsClosable(closable && bar->count() > 1);
            });
            m_header->update();
            break;
        default:
            break;
        }
        return false;
    }

    QWidget *const m_window;
    QTabWidget *const m_tabs;
    QTabBar *const m_bar;
    Header *const m_header;
    const bool m_closable;
    QList<Grip *> m_grips;
    std::optional<QPoint> m_from;
};

// The header has the color of the terminal, so it draws itself again when that changes.
class Follower : public QObject
{
public:
    explicit Follower(QWidget *display)
        : QObject(display)
    {
        display->setProperty(Owned, true);
        display->installEventFilter(this);
    }

    bool eventFilter(QObject *watched, QEvent *event) override
    {
        if (event->type() == QEvent::PaletteChange || event->type() == QEvent::Show) {
            const auto window = static_cast<QWidget *>(watched)->window();
            window->update();
            const auto tabs = window->findChildren<QTabWidget *>();
            for (const auto each : tabs) {
                if (Terminal::owns(each)) {
                    for (const auto child : each->findChildren<QWidget *>(Qt::FindDirectChildrenOnly)) {
                        child->update();
                    }
                }
            }
        }
        return QObject::eventFilter(watched, event);
    }
};

// The line above each part of a split window. The one that has the keyboard has the mark.
class PartHeader : public QObject
{
public:
    explicit PartHeader(QWidget *bar)
        : QObject(bar)
    {
        bar->setProperty(Owned, true);
        bar->installEventFilter(this);
    }

    bool eventFilter(QObject *watched, QEvent *event) override
    {
        if (event->type() != QEvent::Paint) {
            return QObject::eventFilter(watched, event);
        }
        const auto bar = static_cast<QWidget *>(watched);
        const Colors colors(bar);
        const bool typing = bar->parentWidget()->hasFocus();
        QPainter painter(bar);
        painter.fillRect(bar->rect(), colors.sheet);
        painter.fillRect(QRect(0, 0, bar->width(), 1), mix(colors.sheet, colors.text, .12));
        const QColor color = typing ? colors.text : colors.quiet;
        const auto labels = bar->findChildren<QLabel *>(Qt::FindDirectChildrenOnly);
        for (const auto label : labels) {
            if (typing && label->isVisible() && !label->text().isEmpty()) {
                mark(&painter, label->geometry().center().x() + 1, bar->height() - 3, colors);
            }
            if (QPalette palette = label->palette(); palette.color(QPalette::WindowText) != color) {
                palette.setColor(QPalette::WindowText, color);
                label->setPalette(palette);
            }
        }
        return true;
    }
};
}

void Terminal::adopt(QWidget *widget)
{
    if (widget->inherits("Konsole::TerminalDisplay") && !owns(widget)) {
        new Follower(widget);
        return;
    }
    if (widget->inherits("Konsole::TerminalHeaderBar")) {
        if (!owns(widget)) {
            new PartHeader(widget);
        }
        return;
    }
    // A window gets its style just before it shows, when everything in it is there.
    if (!widget->inherits("Konsole::MainWindow") || !widget->windowHandle() || widget->isVisible()
        || !QGuiApplication::platformName().startsWith(QLatin1String("wayland"))) {
        return;
    }
    const auto all = widget->findChildren<QTabWidget *>();
    for (const auto tabs : all) {
        if (tabs->inherits("Konsole::TabbedViewContainer") && !owns(tabs) && tabs->tabPosition() == QTabWidget::North && !tabs->tabBarAutoHide()
            && !tabs->tabBar()->isHidden()) {
            new TerminalFrame(widget, tabs);
            return;
        }
    }
}

bool Terminal::owns(const QWidget *widget)
{
    return widget && widget->property(Owned).toBool();
}

QSize Terminal::tabSize(const QStyleOptionTab *tab, const QWidget *bar)
{
    const Sizes sizes(bar->font());
    const bool open = tab->state & QStyle::State_Selected;
    const int icon = tab->icon.isNull() ? 0 : int(sizes.icon + sizes.gap);
    const int text = QFontMetrics(tabFont(bar, open)).horizontalAdvance(tab->text);
    const int close = tab->rightButtonSize.isEmpty() ? 0 : tab->rightButtonSize.width() + int(sizes.gap);
    return {int(sizes.edge * 2.4) + icon + qMin(text, int(sizes.font * 16)) + close, int(sizes.header - Frame::Line)};
}

QRect Terminal::tabWidgetPart(QStyle::SubElement part, const QStyleOption *option, const QWidget *tabs)
{
    const auto frame = qstyleoption_cast<const QStyleOptionTabWidgetFrame *>(option);
    const int width = tabs->width(), height = int(Sizes(titleFont()).header - Frame::Line);
    const int left = frame ? frame->leftCornerWidgetSize.width() : 0, right = frame ? frame->rightCornerWidgetSize.width() : 0;
    const int buttons = 4 * height;   // new tab, minimize, maximize, close
    switch (part) {
    case QStyle::SE_TabWidgetTabBar: {
        const QTabBar *bar = static_cast<const QTabWidget *>(tabs)->tabBar();
        const int room = width - left - right - buttons, wide = qBound(0, bar->sizeHint().width(), room);
        // A single one is the title: in the middle of the window, or of the room beside the buttons
        const int start = bar->count() > 1 ? left : qBound(left, (width - wide) / 2, left + room - wide);
        return QRect(start, 0, wide, height);
    }
    case QStyle::SE_TabWidgetLeftCorner:
        return QRect(0, 0, left, height);
    case QStyle::SE_TabWidgetRightCorner:
        return QRect(width - buttons - right, 0, right, height);
    default:
        return QRect(0, height, width, tabs->height() - height);
    }
}

QRect Terminal::closeButton(const QStyleOptionTab *tab, const QWidget *bar)
{
    const Sizes sizes(bar->font());
    QRect rect(QPoint(), tab->rightButtonSize);
    rect.moveCenter(tab->rect.center());
    rect.moveRight(tab->rect.right() - int(sizes.edge * .7));
    return rect;
}

void Terminal::drawTab(const QStyleOptionTab *tab, QPainter *painter, const QWidget *bar)
{
    const Colors colors(bar);
    const Sizes sizes(bar->font());
    const QRectF rect = tab->rect;
    const bool open = tab->state & QStyle::State_Selected, over = tab->state & QStyle::State_MouseOver;
    painter->save();
    painter->translate(rect.topLeft());
    if (over && !open) {
        painter->setRenderHint(QPainter::Antialiasing);
        painter->setPen(Qt::NoPen);
        painter->setBrush(mix(colors.sheet, colors.text, .07));
        painter->drawRoundedRect(QRectF(4, 5, rect.width() - 8, rect.height() - 10), 8, 8);
    }
    // Konsole colors the name of a tab where something happened, for the desktop's own background.
    QColor called = tab->palette.color(QPalette::WindowText);
    if (qAbs(called.lightnessF() - colors.sheet.lightnessF()) < .3) {
        called = colors.text;
    }
    const QColor color = open ? (colors.active ? colors.text : colors.quiet) : called != bar->palette().color(QPalette::WindowText) ? called : over ? colors.text : colors.quiet;
    qreal start = sizes.edge;
    if (!tab->icon.isNull()) {
        Frame::icon(painter, tab->icon, QRectF(start, (rect.height() - sizes.icon) / 2, sizes.icon, sizes.icon), color);
        start += sizes.icon + sizes.gap;
    }
    const QFont font = tabFont(bar, open);
    const qreal end = tab->rightButtonSize.isEmpty() ? rect.width() - sizes.edge * .7 : closeButton(tab, bar).left() - rect.left() - sizes.gap * .5;
    // Konsole itself takes away the start of a long name and puts dots there. One place with dots is enough.
    const bool cut = tab->text.startsWith(QLatin1String("...")) || tab->text.startsWith(QChar(0x2026));
    const QString name = QFontMetricsF(font).elidedText(tab->text, cut ? Qt::ElideLeft : Qt::ElideMiddle, end - start, Qt::TextShowMnemonic);
    if (open && static_cast<const QTabBar *>(bar)->count() > 1) {
        mark(painter, start + QFontMetricsF(font).size(Qt::TextShowMnemonic, name).width() / 2, rect.height() - 5, colors);
    }
    painter->setFont(font);
    painter->setPen(color);
    painter->drawText(QRectF(start, 0, end - start, rect.height()), Qt::AlignVCenter | Qt::AlignLeft | Qt::TextShowMnemonic, name);
    painter->restore();
}

void Terminal::drawClose(const QStyleOption *option, QPainter *painter, const QWidget *button)
{
    const auto bar = static_cast<const QTabBar *>(button->parentWidget());
    const bool open = option->state & QStyle::State_Selected;
    if (const QPoint mouse = bar->mapFromGlobal(QCursor::pos()); !open && !(bar->underMouse() && bar->tabAt(mouse) == bar->tabAt(button->geometry().center()))) {
        return;   // only the open tab and the one under the mouse show it
    }
    const Colors colors(bar);
    const Sizes sizes(bar->font());
    const bool over = option->state & QStyle::State_MouseOver && option->state & QStyle::State_Enabled;
    const QColor color = open && colors.active ? colors.text : colors.quiet;
    if (over) {
        painter->save();
        painter->setRenderHint(QPainter::Antialiasing);
        painter->setPen(Qt::NoPen);
        painter->setBrush(mix(colors.sheet, color, .2));
        painter->drawRoundedRect(option->rect, 5, 5);
        painter->restore();
    }
    Frame::beginSign(painter, QRectF(option->rect).center(), sizes, color);
    painter->drawLine(QPointF(-4, -4), QPointF(4, 4));
    painter->drawLine(QPointF(-4, 4), QPointF(4, -4));
    painter->restore();
}

void Terminal::drawScroll(const QStyleOptionToolButton *option, QPainter *painter, const QWidget *button)
{
    const Colors colors(button);
    const bool enabled = option->state & QStyle::State_Enabled, over = enabled && option->state & QStyle::State_MouseOver;
    const int side = option->arrowType == Qt::LeftArrow ? -1 : 1;
    painter->fillRect(option->rect, colors.sheet);   // a tab may lie below
    Frame::beginSign(painter, QRectF(option->rect).center(), Sizes(button->parentWidget()->font()),
                     over ? colors.text : enabled ? colors.quiet : mix(colors.sheet, colors.text, .25));
    painter->drawPolyline(QPolygonF{QPointF(-4 * side, -7), QPointF(4 * side, 0), QPointF(-4 * side, 7)});
    painter->restore();
}
