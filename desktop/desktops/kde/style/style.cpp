// Valcon widget style: how buttons, fields, tabs, menus and lists look inside applications.
// It draws the parts that give an application its character and leaves the rest to Breeze.
// Parts have round corners and thin lines.
// All colours come from the palette, so every Valcon theme gets matching applications.
#include "../frame/shape.h"
#include "terminal.h"

#include <QAbstractItemView>
#include <QApplication>
#include <QComboBox>
#include <QEvent>
#include <QHeaderView>
#include <QItemDelegate>
#include <QLabel>
#include <QPainter>
#include <QPainterPath>
#include <QPlainTextEdit>
#include <QProxyStyle>
#include <QStyleFactory>
#include <QStyleOption>
#include <QStylePlugin>
#include <QTabBar>
#include <QTableView>
#include <QTextEdit>

namespace
{
constexpr int ScrollBarWidth = 14;
constexpr qreal Round = 8, Cut = 10;    // the corners of buttons and fields
constexpr qreal MenuRound = 10, MenuCut = 14, ItemRound = 6;
constexpr int WordsIn = 5;      // more room before the words of a list, because of its round corners

QColor faded(QColor color, qreal opacity)
{
    color.setAlphaF(color.alphaF() * opacity);
    return color;
}

// The colours of one control, in its present state.
struct Look {
    explicit Look(const QStyleOption *option)
        : enabled(option->state & QStyle::State_Enabled)
        , hover(enabled && option->state & QStyle::State_MouseOver)
        , down(enabled && option->state & QStyle::State_Sunken)
        , on(option->state & QStyle::State_On)
        , focus(enabled && option->state & QStyle::State_HasFocus)
        , keyboard(focus && option->state & QStyle::State_KeyboardFocusChange)
        , text(option->palette.color(QPalette::WindowText))
        , field(option->palette.color(QPalette::Base))
        , dark(option->palette.color(QPalette::Window).lightness() < 128)
        , accent(option->palette.color(QPalette::Active, QPalette::Highlight))
        , onAccent(option->palette.color(QPalette::Active, QPalette::HighlightedText))
    {
        if (!enabled) {
            accent = faded(accent, .45);
        }
    }
    // A layer of the text colour shows on any background, light or dark.
    QColor layer(qreal opacity) const
    {
        return faded(text, enabled ? opacity : opacity * .5);
    }

    bool enabled, hover, down, on, focus, keyboard;
    QColor text, field;
    bool dark;
    QColor accent, onAccent;
};

// A box on whole pixels, with a line inside its edge.
void box(QPainter *painter, const QRectF &rect, const QColor &fill, const QColor &line = Qt::transparent, qreal width = 1)
{
    if (fill.alpha()) {
        painter->fillRect(line.alpha() ? rect.adjusted(width, width, -width, -width) : rect, fill);
    }
    if (line.alpha()) {
        painter->fillRect(QRectF(rect.left(), rect.top(), rect.width(), width), line);
        painter->fillRect(QRectF(rect.left(), rect.bottom() - width, rect.width(), width), line);
        painter->fillRect(QRectF(rect.left(), rect.top() + width, width, rect.height() - 2 * width), line);
        painter->fillRect(QRectF(rect.right() - width, rect.top() + width, width, rect.height() - 2 * width), line);
    }
}

// A part with round corners and a line just inside its edge.
void part(QPainter *painter, const QRectF &rect, const QBrush &fill, const QBrush &line, qreal radius, qreal cut = 0)
{
    painter->save();
    painter->setRenderHint(QPainter::Antialiasing);
    const QPainterPath path = Shape::outline(rect.adjusted(.5, .5, -.5, -.5), radius, cut);
    painter->fillPath(path, fill);
    if (line.style() != Qt::NoBrush) {
        painter->strokePath(path, QPen(line, 1));
    }
    painter->restore();
}

QColor mixed(const QColor &a, const QColor &b, qreal share)
{
    return QColor::fromRgbF(a.redF() + (b.redF() - a.redF()) * share, a.greenF() + (b.greenF() - a.greenF()) * share,
                            a.blueF() + (b.blueF() - a.blueF()) * share, a.alphaF());
}

// How much white is in the upper edge of a part in the accent color. A dark one would shine with as much
// as a pale one.
qreal light(const QColor &accent)
{
    return accent.lightnessF() > .4 ? .2 : .06;
}

void chevron(QPainter *painter, const QPointF &centre, bool up, const QColor &color)
{
    const qreal w = 4, h = up ? -2 : 2;
    painter->save();
    painter->setRenderHint(QPainter::Antialiasing);
    painter->setPen(QPen(color, 1.5, Qt::SolidLine, Qt::SquareCap, Qt::MiterJoin));
    painter->drawPolyline(QPolygonF{{centre.x() - w, centre.y() - h}, {centre.x(), centre.y() + h}, {centre.x() + w, centre.y() - h}});
    painter->restore();
}

// Applications mark settings that differ from the default. Breeze knows how to show that.
bool marked(const QStyleOption *option, const QWidget *widget)
{
    const QObject *object = widget ? static_cast<const QObject *>(widget) : option->styleObject;
    return object && object->property("_kde_highlight_neutral").toBool();
}

// The chosen entry of a menu or an open list: in a little of the accent color, so its words keep their color.
void chosenEntry(QPainter *painter, const QRectF &row, const QColor &accent)
{
    part(painter, row, faded(accent, .16), faded(accent, .2), ItemRound);
}

// KDE's dialogs with a list of pages write the open page's name in the color for words on the accent.
// With the usual color the page is lit like any other row.
class PageList : public QObject
{
    Q_OBJECT

public:
    explicit PageList(QWidget *list)
        : QObject(list)
    {
        list->installEventFilter(this);
        useUsualWords(list);
    }

    bool eventFilter(QObject *list, QEvent *event) override
    {
        if (event->type() == QEvent::PaletteChange) {
            useUsualWords(static_cast<QWidget *>(list));
        }
        return false;
    }

private:
    static void useUsualWords(QWidget *list)
    {
        QPalette palette = list->palette();
        for (const auto group : {QPalette::Active, QPalette::Inactive, QPalette::Disabled}) {
            palette.setBrush(group, QPalette::HighlightedText, palette.brush(group, QPalette::Text));
        }
        if (palette != list->palette()) {
            list->setPalette(palette);
        }
    }
};

// Qt writes the color of a link into the text when it reads it, so after a change of the theme it reads it again.
class LinkColor : public QObject
{
    Q_OBJECT

public:
    using QObject::QObject;

    bool eventFilter(QObject *object, QEvent *event) override
    {
        if (event->type() == QEvent::PaletteChange) {
            const auto label = static_cast<QLabel *>(object);
            const QString text = label->text();
            if (text.contains(QLatin1String("<a "), Qt::CaseInsensitive) && label->textFormat() != Qt::PlainText) {
                label->setText(text + QLatin1Char(' '));    // the same text would change nothing
                label->setText(text);
            }
        }
        return false;
    }
};

// The rows in the open list of a combo box.
class ChoiceDelegate : public QItemDelegate
{
public:
    using QItemDelegate::QItemDelegate;

    void paint(QPainter *painter, const QStyleOptionViewItem &option, const QModelIndex &index) const override
    {
        QStyleOptionViewItem plain(option);
        plain.rect.adjust(4, 0, -4, 0);
        if (option.state & QStyle::State_Selected) {
            chosenEntry(painter, QRectF(option.rect).adjusted(3, 1, -3, -1), option.palette.color(QPalette::Active, QPalette::Highlight));
            plain.state &= ~QStyle::State_Selected;
        }
        if (index.data(Qt::AccessibleDescriptionRole).toString() == QLatin1String("separator")) {
            painter->fillRect(QRect(option.rect.left() + 6, option.rect.center().y(), option.rect.width() - 12, 1),
                              faded(option.palette.color(QPalette::Text), .16));
        } else {
            QItemDelegate::paint(painter, plain, index);
        }
    }

    QSize sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const override
    {
        return QItemDelegate::sizeHint(option, index) + QSize(8, 10);
    }
};

bool besideContent(QTabBar::Shape shape, QTabBar::Shape round, QTabBar::Shape triangular)
{
    return shape == round || shape == triangular;
}
}

bool isText(const QWidget *widget)
{
    return qobject_cast<const QTextEdit *>(widget) || qobject_cast<const QPlainTextEdit *>(widget);
}

class ValconStyle : public QProxyStyle
{
    Q_OBJECT
public:
    ValconStyle()
        : QProxyStyle(base())
    {
    }

    using QProxyStyle::polish;
    void polish(QPalette &palette) override
    {
        QProxyStyle::polish(palette);
        // KDE makes these from the window's color. From one that is nearly black it makes a light blue.
        if (palette.color(QPalette::Active, QPalette::Window).lightnessF() < .15) {
            for (const auto group : {QPalette::Active, QPalette::Inactive, QPalette::Disabled}) {
                const QColor window = palette.color(group, QPalette::Window), text = palette.color(group, QPalette::WindowText);
                palette.setColor(group, QPalette::Shadow, Qt::black);
                palette.setColor(group, QPalette::Dark, mixed(window, Qt::black, .3));
                palette.setColor(group, QPalette::Mid, mixed(window, text, .08));
                palette.setColor(group, QPalette::Midlight, mixed(window, text, .13));
            }
        }
    }

    void polish(QWidget *widget) override
    {
        // Applications can bring their own rows, but the usual ones get our highlight.
        const auto combo = qobject_cast<QComboBox *>(widget);
        const bool usual = combo && combo->view()->itemDelegate() && combo->view()->itemDelegate()->inherits("QComboBoxDelegate");
        QProxyStyle::polish(widget);
        if (usual) {
            combo->view()->setItemDelegate(new ChoiceDelegate(combo->view()));
        }
        if (widget->inherits("KDEPrivate::KPageListView") && !widget->findChild<PageList *>(Qt::FindDirectChildrenOnly)) {
            new PageList(widget);
        }
        if (qobject_cast<QLabel *>(widget)) {
            widget->installEventFilter(&m_links);
        }
        // Gwenview brings a palette of its own, with KDE's light blue behind the folder's address.
        if (widget->inherits("KUrlNavigator") && widget->parentWidget() && widget->parentWidget()->backgroundRole() == QPalette::Mid) {
            widget->parentWidget()->setBackgroundRole(QPalette::Window);
        }
        if (const auto area = qobject_cast<QAbstractScrollArea *>(widget); isText(widget) && area->frameShape() == QFrame::StyledPanel) {
            area->viewport()->setAutoFillBackground(false);     // the frame has the color, and round corners
        }
        Terminal::adopt(widget);
    }

    void polish(QApplication *application) override
    {
        QProxyStyle::polish(application);
        application->installEventFilter(this);      // after Breeze, so it comes before Breeze
    }

    void unpolish(QApplication *application) override
    {
        application->removeEventFilter(this);
        QProxyStyle::unpolish(application);
    }
    using QProxyStyle::unpolish;

    // Breeze puts the list's color behind its scroll bars, also where the list itself is see-through: a dark strip on a card.
    bool eventFilter(QObject *object, QEvent *event) override
    {
        if (event->type() == QEvent::Paint) {
            const auto area = qobject_cast<QAbstractScrollArea *>(object);
            if (area && area->viewport() && !area->viewport()->autoFillBackground()) {
                object->event(event);
                return true;
            }
        }
        return QProxyStyle::eventFilter(object, event);
    }

    void drawPrimitive(PrimitiveElement element, const QStyleOption *option, QPainter *painter, const QWidget *widget) const override
    {
        const Look look(option);
        switch (element) {
        case PE_PanelButtonCommand:
            if (!marked(option, widget)) {
                return button(option, painter, look);
            }
            break;
        case PE_PanelButtonTool:
            return toolButton(option->rect, painter, look, option->state & State_AutoRaise);
        case PE_PanelLineEdit:
            if (const auto frame = qstyleoption_cast<const QStyleOptionFrame *>(option); frame && frame->lineWidth > 0 && !marked(option, widget)) {
                return field(option->rect, painter, look);
            }
            break;
        case PE_FrameLineEdit:
            if (!marked(option, widget)) {
                return part(painter, option->rect, Qt::NoBrush, fieldLine(look), Round);
            }
            break;
        case PE_PanelItemViewRow:
            // A table asks for the whole row before it draws its cells, which show themselves that they are chosen.
            if (const auto item = qstyleoption_cast<const QStyleOptionViewItem *>(option); item && item->state & State_Selected) {
                QStyleOptionViewItem row(*item);
                row.state &= ~State_Selected;
                return QProxyStyle::drawPrimitive(element, &row, painter, widget);
            }
            break;
        case PE_PanelItemViewItem:
            // Rows that keep their usual color of words when they are chosen want the light, the others the full accent.
            return viewItem(option, painter, look, widget, option->palette.brush(QPalette::HighlightedText) == option->palette.brush(QPalette::Text));
        case PE_FrameFocusRect:
            // The light on a chosen row shows where the keyboard is. Only a row that is not chosen needs a line around it.
            if (qobject_cast<const QAbstractItemView *>(widget ? static_cast<const QObject *>(widget) : option->styleObject)) {
                const auto focus = qstyleoption_cast<const QStyleOptionFocusRect *>(option);
                if (!(option->state & State_Selected) && !(focus && focus->backgroundColor == option->palette.color(QPalette::Active, QPalette::Highlight))) {
                    part(painter, option->rect, Qt::NoBrush, faded(look.accent, .6), ItemRound, Cut - 2);
                }
                return;
            }
            break;
        case PE_PanelScrollAreaCorner:
            if (const auto area = qobject_cast<const QAbstractScrollArea *>(widget); area && !area->viewport()->autoFillBackground()) {
                return;
            }
            break;
        case PE_IndicatorHeaderArrow:
            if (const auto header = qstyleoption_cast<const QStyleOptionHeader *>(option)) {
                return chevron(painter, QRectF(option->rect).center(), header->sortIndicator == QStyleOptionHeader::SortDown, look.accent);
            }
            break;
        case PE_IndicatorCheckBox:
        case PE_IndicatorItemViewItemCheck:
            if (!marked(option, widget)) {
                return checkBox(option->rect, painter, look, option->state & State_NoChange);
            }
            break;
        case PE_IndicatorRadioButton:
            if (!marked(option, widget)) {
                return radioButton(option->rect, painter, look);
            }
            break;
        case PE_FrameTabWidget:
            return part(painter, option->rect, Qt::NoBrush, look.layer(.12), Round);
        case PE_FrameGroupBox:
            return part(painter, option->rect, Shape::lit(option->rect, look.layer(look.dark ? .05 : .01), look.layer(.025)), look.layer(.12), MenuRound, MenuCut);
        case PE_FrameTabBarBase:
            return Terminal::owns(widget) ? void() : tabBarBase(option, painter, look);
        case PE_IndicatorTabTear:
        case PE_IndicatorTabTearRight:
            if (Terminal::owns(widget)) {
                return;   // the arrows show that there are more tabs
            }
            break;
        case PE_IndicatorTabClose:
            if (widget && Terminal::owns(widget->parentWidget())) {
                return Terminal::drawClose(option, painter, widget);
            }
            break;
        case PE_PanelTipLabel:
            return popup(option->rect, painter, widget, option->palette.color(QPalette::ToolTipBase), faded(option->palette.color(QPalette::ToolTipText), .2), ItemRound);
        case PE_PanelMenu:
            return popup(option->rect, painter, widget, option->palette.color(QPalette::Window), look.layer(.2), MenuRound);
        case PE_Frame: {
            const auto frame = qstyleoption_cast<const QStyleOptionFrame *>(option);
            const bool list = qobject_cast<const QAbstractItemView *>(widget);
            const bool someSides = widget && (widget->property("_breeze_borders_sides").isValid() || widget->property("_kde_side_panel_view").toBool());
            if (frame && !someSides) {
                if (option->state & (State_Sunken | State_Raised)) {
                    // A list shows where the focus is by its selected row.
                    // The rows inside are square, so its corners are only a little round.
                    part(painter, option->rect, option->palette.color(QPalette::Base), list ? look.layer(.12) : fieldLine(look), isText(widget) ? Round : 4);
                }
                return;
            }
            if (frame && list) {
                QStyleOptionFrame quiet(*frame);
                quiet.state &= ~(State_HasFocus | State_MouseOver);
                return QProxyStyle::drawPrimitive(element, &quiet, painter, widget);
            }
            break;
        }
        default:
            break;
        }
        QProxyStyle::drawPrimitive(element, option, painter, widget);
    }

    void drawControl(ControlElement element, const QStyleOption *option, QPainter *painter, const QWidget *widget) const override
    {
        const Look look(option);
        switch (element) {
        case CE_PushButtonBevel:
            return proxy()->drawPrimitive(PE_PanelButtonCommand, option, painter, widget);
        case CE_PushButtonLabel:
            if (const auto label = qstyleoption_cast<const QStyleOptionButton *>(option); label && look.enabled && isMain(label)) {
                QStyleOptionButton dark(*label);
                dark.palette.setColor(QPalette::ButtonText, look.onAccent);
                dark.palette.setColor(QPalette::WindowText, look.onAccent);
                return QProxyStyle::drawControl(element, &dark, painter, widget);
            }
            break;
        case CE_MenuBarItem:
            if (const auto item = qstyleoption_cast<const QStyleOptionMenuItem *>(option)) {
                QStyleOptionMenuItem plain(*item);
                if (look.enabled && item->state & (State_Selected | State_Sunken)) {
                    part(painter, QRectF(item->rect).adjusted(1, 2, -1, -2), look.layer(item->state & State_Sunken ? .16 : .09), Qt::NoBrush, ItemRound);
                }
                plain.state &= ~(State_Selected | State_Sunken);
                return QProxyStyle::drawControl(element, &plain, painter, widget);
            }
            break;
        case CE_MenuItem:
            if (const auto item = qstyleoption_cast<const QStyleOptionMenuItem *>(option); item && item->menuItemType != QStyleOptionMenuItem::Separator) {
                return menuItem(*item, painter, look, widget);
            }
            break;
        case CE_ItemViewItem:
            // What is chosen in a list is in a little of the accent color, so its words and drawings keep their colors.
            if (const auto item = qstyleoption_cast<const QStyleOptionViewItem *>(option); item && item->state & State_Selected) {
                viewItem(item, painter, look, widget, true);
                QStyleOptionViewItem words(*item);
                words.state &= ~(State_Selected | State_MouseOver | State_HasFocus);
                words.features &= ~QStyleOptionViewItem::Alternate;
                words.backgroundBrush = Qt::NoBrush;
                return QProxyStyle::drawControl(element, &words, painter, widget);
            }
            break;
        case CE_HeaderSection:
        case CE_HeaderEmptyArea:
            return headerSection(option, painter, look, widget);
        case CE_HeaderLabel:
            // The names of the columns are quieter than what is in them. The one that sorts the list stands out.
            if (const auto header = qstyleoption_cast<const QStyleOptionHeaderV2 *>(option)) {
                QStyleOptionHeaderV2 name(*header);
                if (header->sortIndicator == QStyleOptionHeader::None) {
                    for (const auto role : {QPalette::ButtonText, QPalette::WindowText, QPalette::Text}) {
                        name.palette.setColor(role, faded(header->palette.color(role), .68));
                    }
                }
                if (header->orientation == Qt::Horizontal) {    // Breeze sets them a little further in than the words of the rows below
                    name.rect.translate(header->direction == Qt::RightToLeft ? 3 : -3, 0);
                }
                return QProxyStyle::drawControl(element, &name, painter, widget);
            }
            break;
        case CE_ProgressBar:
            // Breeze also knows how to show progress of unknown length.
            if (const auto bar = qstyleoption_cast<const QStyleOptionProgressBar *>(option); bar && bar->maximum > bar->minimum) {
                part(painter, proxy()->subElementRect(SE_ProgressBarGroove, bar, widget), look.layer(.12), Qt::NoBrush, 3);
                if (const QRectF done = proxy()->subElementRect(SE_ProgressBarContents, bar, widget); !done.isEmpty()) {
                    part(painter, done, look.accent, Qt::NoBrush, 3);
                }
                if (bar->textVisible) {
                    QStyleOptionProgressBar label(*bar);
                    label.rect = proxy()->subElementRect(SE_ProgressBarLabel, bar, widget);
                    proxy()->drawControl(CE_ProgressBarLabel, &label, painter, widget);
                }
                return;
            }
            break;
        case CE_TabBarTabShape:
            if (const auto tab = qstyleoption_cast<const QStyleOptionTab *>(option)) {
                return Terminal::owns(widget) ? Terminal::drawTab(tab, painter, widget) : tabShape(tab, painter, look);
            }
            break;
        case CE_TabBarTabLabel:
            if (Terminal::owns(widget)) {
                return;   // drawn with the shape
            }
            if (const auto tab = qstyleoption_cast<const QStyleOptionTab *>(option); tab) {
                QStyleOptionTab quiet(*tab);
                quiet.state &= ~State_HasFocus;   // no line below the word: the card's edge shows the keyboard
                if (look.enabled && !(tab->state & State_Selected)) {
                    quiet.palette.setColor(QPalette::WindowText, faded(look.text, look.hover ? .9 : .65));
                }
                return QProxyStyle::drawControl(element, &quiet, painter, widget);
            }
            break;
        default:
            break;
        }
        QProxyStyle::drawControl(element, option, painter, widget);
    }

    void drawComplexControl(ComplexControl control, const QStyleOptionComplex *option, QPainter *painter, const QWidget *widget) const override
    {
        const Look look(option);
        switch (control) {
        case CC_ComboBox:
            if (const auto combo = qstyleoption_cast<const QStyleOptionComboBox *>(option); combo && !marked(option, widget)) {
                return comboBox(combo, painter, look, widget);
            }
            break;
        case CC_SpinBox:
            if (const auto spin = qstyleoption_cast<const QStyleOptionSpinBox *>(option); spin && spin->frame && !marked(option, widget)) {
                return spinBox(spin, painter, look, widget);
            }
            break;
        case CC_ToolButton:
            if (const auto tool = qstyleoption_cast<const QStyleOptionToolButton *>(option);
                tool && !(widget && qobject_cast<QTabBar *>(widget->parentWidget()))) {
                toolButton(tool->rect, painter, look, tool->state & State_AutoRaise);
                // Breeze adds the icon, the text and the arrow of a menu.
                QStyleOptionToolButton plain(*tool);
                plain.state &= ~(State_MouseOver | State_Sunken | State_On | State_HasFocus);
                plain.state |= State_AutoRaise;
                plain.activeSubControls = SC_None;
                return QProxyStyle::drawComplexControl(control, &plain, painter, widget);
            } else if (tool && Terminal::owns(widget->parentWidget())) {
                return Terminal::drawScroll(tool, painter, widget);
            }
            break;
        case CC_GroupBox:
            QProxyStyle::drawComplexControl(control, option, painter, widget);
            if (option->subControls & SC_GroupBoxCheckBox) {
                checkBox(proxy()->subControlRect(control, option, SC_GroupBoxCheckBox, widget), painter, look, option->state & State_NoChange);
            }
            return;
        case CC_Slider:
            if (const auto slider = qstyleoption_cast<const QStyleOptionSlider *>(option); slider && !marked(option, widget)) {
                return this->slider(slider, painter, look, widget);
            }
            break;
        case CC_ScrollBar:
            if (const auto slider = qstyleoption_cast<const QStyleOptionSlider *>(option)) {
                return scrollBar(slider, painter, look, widget);
            }
            break;
        default:
            break;
        }
        QProxyStyle::drawComplexControl(control, option, painter, widget);
    }

    int pixelMetric(PixelMetric metric, const QStyleOption *option, const QWidget *widget) const override
    {
        return metric == PM_ScrollBarExtent ? ScrollBarWidth : QProxyStyle::pixelMetric(metric, option, widget);
    }

    QRect subElementRect(SubElement element, const QStyleOption *option, const QWidget *widget) const override
    {
        if (Terminal::owns(widget)) {
            switch (element) {
            case SE_TabWidgetTabBar:
            case SE_TabWidgetTabPane:
            case SE_TabWidgetTabContents:
            case SE_TabWidgetLeftCorner:
            case SE_TabWidgetRightCorner:
                return Terminal::tabWidgetPart(element, option, widget);
            case SE_TabBarTabRightButton:
                if (const auto tab = qstyleoption_cast<const QStyleOptionTab *>(option)) {
                    return Terminal::closeButton(tab, widget);
                }
                break;
            default:
                break;
            }
        }
        return QProxyStyle::subElementRect(element, option, widget);
    }

    // The round corners need a little more room before the words than Breeze leaves.
    QRect subControlRect(ComplexControl control, const QStyleOptionComplex *option, SubControl part, const QWidget *widget) const override
    {
        QRect rect = QProxyStyle::subControlRect(control, option, part, widget);
        if (const auto combo = qstyleoption_cast<const QStyleOptionComboBox *>(option);
            combo && control == CC_ComboBox && part == SC_ComboBoxEditField && combo->frame) {
            option->direction == Qt::RightToLeft ? rect.setRight(rect.right() - WordsIn) : rect.setLeft(rect.left() + WordsIn);
        }
        return rect;
    }

    QSize sizeFromContents(ContentsType type, const QStyleOption *option, const QSize &size, const QWidget *widget) const override
    {
        QSize result = QProxyStyle::sizeFromContents(type, option, size, widget);
        switch (type) {
        case CT_ItemViewItem:
            result.rheight() += 4;
            break;
        case CT_PushButton:
            result.rwidth() += 12;
            break;
        case CT_ComboBox:
            result.rwidth() += WordsIn;
            break;
        case CT_TabBarTab:
            if (const auto tab = qstyleoption_cast<const QStyleOptionTab *>(option); tab && Terminal::owns(widget)) {
                return Terminal::tabSize(tab, widget);
            } else if (tab && besideContent(tab->shape, QTabBar::RoundedNorth, QTabBar::TriangularNorth)) {
                result += QSize(12, 6);
            }
            break;
        case CT_MenuItem:
            if (const auto item = qstyleoption_cast<const QStyleOptionMenuItem *>(option); item && item->menuItemType != QStyleOptionMenuItem::Separator) {
                result.rheight() += 2;
            }
            break;
        default:
            break;
        }
        return result;
    }

private:
    static QStyle *base()
    {
        QStyle *style = QStyleFactory::create(QStringLiteral("breeze"));
        return style ? style : QStyleFactory::create(QStringLiteral("fusion"));
    }

    static bool isMain(const QStyleOptionButton *option)
    {
        return option->features & QStyleOptionButton::DefaultButton && !(option->features & QStyleOptionButton::Flat);
    }

    static QColor fieldLine(const Look &look)
    {
        return look.focus ? look.accent : look.layer(look.hover ? .3 : .16);
    }

    static void field(const QRectF &rect, QPainter *painter, const Look &look)
    {
        part(painter, rect, look.field, fieldLine(look), Round);
    }

    // A menu or tip. Its window is see-through where that is possible, so that its corners can be round.
    static void popup(const QRectF &rect, QPainter *painter, const QWidget *widget, const QColor &fill, const QColor &line, qreal radius)
    {
        if (widget && !widget->window()->testAttribute(Qt::WA_TranslucentBackground)) {
            return box(painter, rect, fill, line);
        }
        part(painter, rect, fill, line, radius);
    }

    static void button(const QStyleOption *option, QPainter *painter, const Look &look)
    {
        const auto details = qstyleoption_cast<const QStyleOptionButton *>(option);
        const QRectF rect = option->rect;
        if (details && isMain(details) && look.enabled) {
            const QColor bottom = look.down ? look.accent.darker(115) : look.hover ? mixed(look.accent, Qt::white, .12) : look.accent;
            part(painter, rect, Shape::lit(rect, mixed(bottom, Qt::white, look.down ? 0 : light(look.accent)), bottom),
                 look.keyboard ? QBrush(look.text) : QBrush(Qt::NoBrush), Round, Cut);
        } else {
            toolButton(rect, painter, look, details && details->features & QStyleOptionButton::Flat);
        }
    }

    static void toolButton(const QRectF &rect, QPainter *painter, const Look &look, bool flat)
    {
        if (look.on) {
            part(painter, rect, faded(look.accent, look.hover ? .24 : .17),
                 faded(look.accent, look.keyboard ? 1 : .4), Round, Cut);
            return;
        }
        const QColor line = look.keyboard ? look.accent : flat ? QColor(Qt::transparent) : look.layer(look.hover ? .3 : .2);
        if (flat) {
            part(painter, rect, look.layer(look.down ? .16 : look.hover ? .09 : 0), line, Round, Cut);
        } else if (look.dark) {
            const qreal more = look.down ? -.03 : look.hover ? .05 : 0;
            part(painter, rect, look.layer(.09 + more), line, Round, Cut);
        } else {
            part(painter, rect, look.down ? look.layer(.12) : look.hover ? look.layer(.06) : look.field, line, Round, Cut);
        }
    }

    static void checkBox(const QRectF &area, QPainter *painter, const Look &look, bool partial)
    {
        const qreal size = qMin(18., qMin(area.width(), area.height()));
        QRectF rect(0, 0, size, size);
        rect.moveCenter(area.center());
        const bool filled = look.on || partial;
        part(painter, rect.toRect(), filled ? look.accent : look.field,
             look.keyboard ? look.text : look.hover ? look.accent : filled ? Qt::transparent : look.layer(.36), 5, 5);
        if (!filled) {
            return;
        }
        painter->save();
        painter->setRenderHint(QPainter::Antialiasing);
        painter->setPen(QPen(look.onAccent, size * .12, Qt::SolidLine, Qt::SquareCap, Qt::MiterJoin));
        const auto at = [&](qreal x, qreal y) {
            return rect.topLeft() + QPointF(x, y) * size;
        };
        if (partial) {
            painter->drawLine(at(.3, .5), at(.7, .5));
        } else {
            painter->drawPolyline(QPolygonF{at(.27, .52), at(.43, .68), at(.74, .34)});
        }
        painter->restore();
    }

    static void radioButton(const QRectF &area, QPainter *painter, const Look &look)
    {
        const qreal size = qMin(18., qMin(area.width(), area.height()));
        QRectF rect(0, 0, size, size);
        rect.moveCenter(area.center());
        painter->save();
        painter->setRenderHint(QPainter::Antialiasing);
        painter->setBrush(look.on ? look.accent : look.field);
        painter->setPen(QPen(look.keyboard ? look.text : look.hover || look.on ? look.accent : look.layer(.36), 1.2));
        painter->drawEllipse(rect.adjusted(.6, .6, -.6, -.6));
        if (look.on) {
            painter->setPen(Qt::NoPen);
            painter->setBrush(look.onAccent);
            painter->drawEllipse(rect.center(), size * .19, size * .19);
        }
        painter->restore();
    }

    void menuItem(QStyleOptionMenuItem item, QPainter *painter, Look look, const QWidget *widget) const
    {
        if (look.enabled && item.state & State_Selected) {
            chosenEntry(painter, QRectF(item.rect).adjusted(1, 0, -1, 0), look.accent);
        }
        look.hover = false;
        look.on = item.checked;
        const auto type = item.checkType;
        item.checkType = QStyleOptionMenuItem::NotCheckable;
        item.state &= ~(State_Selected | State_Sunken);
        QProxyStyle::drawControl(CE_MenuItem, &item, painter, widget);
        if (type != QStyleOptionMenuItem::NotCheckable) {
            constexpr int size = 20, margin = 5;   // where Breeze leaves room for the mark
            const QRect mark = visualRect(item.direction, item.rect,
                                          QRect(item.rect.left() + margin, item.rect.top() + (item.rect.height() - size) / 2, size, size));
            type == QStyleOptionMenuItem::Exclusive ? radioButton(mark, painter, look) : checkBox(mark, painter, look, false);
        }
    }

    static void viewItem(const QStyleOption *option, QPainter *painter, const Look &look, const QWidget *widget, bool light)
    {
        const auto item = qstyleoption_cast<const QStyleOptionViewItem *>(option);
        if (item && item->features & QStyleOptionViewItem::Alternate) {
            painter->fillRect(option->rect, option->palette.brush(QPalette::AlternateBase));
        }
        if (item && item->backgroundBrush.style() != Qt::NoBrush) {
            painter->fillRect(option->rect, item->backgroundBrush);
        }
        const auto view = qobject_cast<const QAbstractItemView *>(widget);
        const bool selected = option->state & QStyle::State_Selected;
        if (!selected && (!look.hover || (view && view->selectionMode() == QAbstractItemView::NoSelection))) {
            return;
        }
        // In a window that is not active the selection is muted, and its text has another colour.
        const auto group = !look.enabled ? QPalette::Disabled : option->state & State_Active ? QPalette::Active : QPalette::Inactive;
        const QColor highlight = option->palette.color(group, QPalette::Highlight);
        const QColor fill = selected ? (look.hover ? highlight.lighter(108) : highlight) : look.layer(.07);
        // The cells of a row share one shape: only its two ends are round.
        QRectF shape = option->rect;
        const auto place = item ? item->viewItemPosition : QStyleOptionViewItem::OnlyOne;
        bool first = place == QStyleOptionViewItem::Beginning || place == QStyleOptionViewItem::OnlyOne || place == QStyleOptionViewItem::Invalid;
        bool last = place == QStyleOptionViewItem::End || place == QStyleOptionViewItem::OnlyOne || place == QStyleOptionViewItem::Invalid;
        if (const auto table = qobject_cast<const QTableView *>(widget); table && item && item->index.isValid()
            && table->selectionBehavior() == QAbstractItemView::SelectRows) {    // a table does not say where in the row a cell is
            const int column = table->horizontalHeader()->visualIndex(item->index.column());
            first = column == 0;
            last = column == table->horizontalHeader()->count() - 1;
        }
        const bool mirrored = option->direction == Qt::RightToLeft;
        painter->save();
        painter->setClipRect(option->rect, Qt::IntersectClip);
        shape.adjust((mirrored ? last : first) ? 0 : -20, 0, (mirrored ? first : last) ? 0 : 20, 0);
        const bool tile = shape.height() > 60;
        const qreal radius = tile ? MenuRound : ItemRound, cut = tile ? MenuCut : Cut - 2;
        if (selected && light) {
            const qreal strength = (option->state & State_Active ? 1 : .6) * (look.hover ? 1.2 : 1);
            part(painter, shape, faded(look.accent, .16 * strength),
                 faded(look.accent, .2 * strength), radius, cut);
        } else {
            part(painter, shape, fill, Qt::NoBrush, radius, cut);
        }
        painter->restore();
    }

    // The names of columns stand on the list's own ground, with a line below and a short one between them.
    // Where an app takes that ground away, because its list stands on a card, they do not bring it back.
    static void headerSection(const QStyleOption *option, QPainter *painter, const Look &look, const QWidget *widget)
    {
        const QRectF rect(option->rect);
        const auto header = qstyleoption_cast<const QStyleOptionHeader *>(option);
        const bool upright = header && header->orientation == Qt::Vertical;
        const auto view = qobject_cast<const QAbstractScrollArea *>(widget);
        if (!view || view->viewport()->autoFillBackground()) {
            painter->fillRect(rect, option->palette.brush(QPalette::Base));
        }
        if (header && (look.hover || look.down)) {
            painter->fillRect(rect, look.layer(look.down ? .12 : .06));
        }
        painter->fillRect(upright ? QRectF(rect.right() - 1, rect.top(), 1, rect.height()) : QRectF(rect.left(), rect.bottom() - 1, rect.width(), 1), look.layer(.13));
        if (header && !upright && header->position != QStyleOptionHeader::End && header->position != QStyleOptionHeader::OnlyOneSection) {
            const qreal x = option->direction == Qt::RightToLeft ? rect.left() : rect.right() - 1;
            painter->fillRect(QRectF(x, rect.top() + 9, 1, std::max(0., rect.height() - 19)), look.layer(.13));
        }
    }

    // The open tab is a small card with some of the accent colour. Tabs beside or below their page have a line next to it.
    static void tabShape(const QStyleOptionTab *tab, QPainter *painter, const Look &look)
    {
        const bool selected = tab->state & State_Selected;
        if (!selected && !look.hover) {
            return;
        }
        const QRectF rect = tab->rect;
        const bool above = besideContent(tab->shape, QTabBar::RoundedNorth, QTabBar::TriangularNorth);
        const QRectF inside = above ? rect.adjusted(2, 2, -2, -5) : rect.adjusted(2, 2, -2, -2);
        if (selected) {
            part(painter, inside, faded(look.accent, .13), faded(look.accent, look.keyboard ? .85 : .34), Round, Cut);
        } else {
            part(painter, inside, look.layer(.06), Qt::NoBrush, Round, Cut);
        }
    }

    static void tabBarBase(const QStyleOption *option, QPainter *painter, const Look &look)
    {
        const auto bar = qstyleoption_cast<const QStyleOptionTabBarBase *>(option);
        const QTabBar::Shape shape = bar ? bar->shape : QTabBar::RoundedNorth;
        QRect line(option->rect.left(), option->rect.bottom(), option->rect.width(), 1);
        if (besideContent(shape, QTabBar::RoundedSouth, QTabBar::TriangularSouth)) {
            line.moveTop(option->rect.top());
        } else if (besideContent(shape, QTabBar::RoundedWest, QTabBar::TriangularWest)) {
            line = QRect(option->rect.right(), option->rect.top(), 1, option->rect.height());
        } else if (besideContent(shape, QTabBar::RoundedEast, QTabBar::TriangularEast)) {
            line = QRect(option->rect.left(), option->rect.top(), 1, option->rect.height());
        }
        painter->fillRect(line, look.layer(.12));
    }

    void comboBox(const QStyleOptionComboBox *combo, QPainter *painter, const Look &look, const QWidget *widget) const
    {
        if (combo->subControls & SC_ComboBoxFrame) {
            if (combo->editable) {
                field(combo->rect, painter, look);
            } else {
                toolButton(combo->rect, painter, look, !combo->frame);
            }
        }
        if (combo->subControls & SC_ComboBoxArrow) {
            const QRectF arrow = proxy()->subControlRect(CC_ComboBox, combo, SC_ComboBoxArrow, widget);
            chevron(painter, arrow.center() + QPointF(.5, .5), false, look.layer(look.hover ? 1 : .75));
        }
    }

    void spinBox(const QStyleOptionSpinBox *spin, QPainter *painter, const Look &look, const QWidget *widget) const
    {
        if (spin->subControls & SC_SpinBoxFrame) {
            field(spin->rect, painter, look);
        }
        for (const auto part : {SC_SpinBoxUp, SC_SpinBoxDown}) {
            if (!(spin->subControls & part) || spin->buttonSymbols == QAbstractSpinBox::NoButtons) {
                continue;
            }
            const bool up = part == SC_SpinBoxUp;
            const bool usable = look.enabled && spin->stepEnabled & (up ? QAbstractSpinBox::StepUpEnabled : QAbstractSpinBox::StepDownEnabled);
            const QRectF rect = proxy()->subControlRect(CC_SpinBox, spin, part, widget);
            const bool active = usable && spin->activeSubControls & part;
            chevron(painter, rect.center() + QPointF(.5, .5), up, active ? look.accent : look.layer(usable ? .75 : .3));
        }
    }

    void slider(const QStyleOptionSlider *slider, QPainter *painter, const Look &look, const QWidget *widget) const
    {
        const bool horizontal = slider->orientation == Qt::Horizontal;
        if (slider->subControls & SC_SliderTickmarks && slider->tickPosition != QSlider::NoTicks) {
            QStyleOptionSlider ticks(*slider);
            ticks.subControls = SC_SliderTickmarks;
            QProxyStyle::drawComplexControl(CC_Slider, &ticks, painter, widget);
        }
        const QRectF handle = proxy()->subControlRect(CC_Slider, slider, SC_SliderHandle, widget);
        if (slider->subControls & SC_SliderGroove) {
            const QRectF area = proxy()->subControlRect(CC_Slider, slider, SC_SliderGroove, widget);
            QRectF groove = horizontal ? QRectF(area.left(), handle.center().y() - 2, area.width(), 4) : QRectF(handle.center().x() - 2, area.top(), 4, area.height());
            part(painter, groove, look.layer(.16), Qt::NoBrush, 2);
            // The filled part runs from the lowest value to the handle.
            if (horizontal) {
                slider->upsideDown ? groove.setLeft(handle.center().x()) : groove.setRight(handle.center().x());
            } else {
                slider->upsideDown ? groove.setTop(handle.center().y()) : groove.setBottom(handle.center().y());
            }
            if (!groove.isEmpty()) {
                part(painter, groove, look.accent, Qt::NoBrush, 2);
            }
        }
        if (slider->subControls & SC_SliderHandle) {
            const bool active = look.enabled && slider->activeSubControls & SC_SliderHandle;
            QRectF knob(0, 0, 18, 18);
            knob.moveCenter(handle.center());
            knob = knob.toRect();
            if (active || look.keyboard) {
                part(painter, knob.adjusted(-3, -3, 3, 3), faded(look.accent, look.down ? .4 : .25), Qt::NoBrush, 12);
            }
            // Opaque underneath, so the groove does not show through a disabled handle.
            part(painter, knob, slider->palette.color(QPalette::Window), Qt::NoBrush, 9);
            part(painter, knob.adjusted(1, 1, -1, -1), Shape::lit(knob, mixed(look.accent, Qt::white, 1.5 * light(look.accent)), look.accent), Qt::NoBrush, 8);
        }
    }

    // A slim bar without a trough. It turns to the accent colour while it is dragged.
    void scrollBar(const QStyleOptionSlider *bar, QPainter *painter, const Look &look, const QWidget *widget) const
    {
        if (!look.enabled || bar->maximum <= bar->minimum) {
            return;
        }
        QRectF rect = proxy()->subControlRect(CC_ScrollBar, bar, SC_ScrollBarSlider, widget);
        const bool over = look.hover && bar->activeSubControls & SC_ScrollBarSlider;
        const bool dragged = look.down && over;
        const qreal thick = look.hover || dragged ? 8 : 6;
        if (bar->orientation == Qt::Horizontal) {
            rect = QRectF(rect.left() + 2, bar->rect.center().y() + .5 - thick / 2, rect.width() - 4, thick);
        } else {
            rect = QRectF(bar->rect.center().x() + .5 - thick / 2, rect.top() + 2, thick, rect.height() - 4);
        }
        part(painter, rect, dragged ? look.accent : look.layer(over ? .5 : look.hover ? .38 : .26), Qt::NoBrush, thick / 2);
    }

    LinkColor m_links;
};

class ValconStylePlugin : public QStylePlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QStyleFactoryInterface_iid FILE "valcon.json")
public:
    QStyle *create(const QString &key) override
    {
        return key.compare(QLatin1String("valcon"), Qt::CaseInsensitive) == 0 ? new ValconStyle : nullptr;
    }
};

#include "style.moc"
