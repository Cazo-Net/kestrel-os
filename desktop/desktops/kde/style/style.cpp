// Valcon widget style: how buttons, fields, tabs, menus and lists look inside applications.
// It draws the parts that give an application its character and leaves the rest to Breeze.
// Shapes are square with thin lines. The main button and the open tab carry Valcon's 45 degree cut.
// All colours come from the palette, so every Valcon theme gets matching applications.
#include "terminal.h"

#include <QAbstractItemView>
#include <QComboBox>
#include <QItemDelegate>
#include <QPainter>
#include <QPainterPath>
#include <QProxyStyle>
#include <QStyleFactory>
#include <QStyleOption>
#include <QStylePlugin>
#include <QTabBar>

namespace
{
constexpr int ScrollBarWidth = 14;
constexpr qreal Cut = 9;        // the corner of the main button
constexpr qreal Slant = 14;     // the right edge of a tab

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
    QColor text, field, accent, onAccent;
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

void shape(QPainter *painter, const QPolygonF &polygon, const QColor &fill)
{
    painter->save();
    painter->setRenderHint(QPainter::Antialiasing);
    painter->setPen(Qt::NoPen);
    painter->setBrush(fill);
    painter->drawPolygon(polygon);
    painter->restore();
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
            box(painter, option.rect, option.palette.color(QPalette::Active, QPalette::Highlight));
            plain.palette.setColor(QPalette::Text, option.palette.color(QPalette::Active, QPalette::HighlightedText));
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

class ValconStyle : public QProxyStyle
{
    Q_OBJECT
public:
    ValconStyle()
        : QProxyStyle(base())
    {
    }

    using QProxyStyle::polish;
    void polish(QWidget *widget) override
    {
        // Applications can bring their own rows, but the usual ones get our highlight.
        const auto combo = qobject_cast<QComboBox *>(widget);
        const bool usual = combo && combo->view()->itemDelegate() && combo->view()->itemDelegate()->inherits("QComboBoxDelegate");
        QProxyStyle::polish(widget);
        if (usual) {
            combo->view()->setItemDelegate(new ChoiceDelegate(combo->view()));
        }
        Terminal::adopt(widget);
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
                return box(painter, option->rect, Qt::transparent, fieldLine(look));
            }
            break;
        case PE_PanelItemViewItem:
            return viewItem(option, painter, look, widget);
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
            return box(painter, option->rect, Qt::transparent, look.layer(.12));
        case PE_FrameTabBarBase:
            return Terminal::owns(widget) ? void() : tabBarBase(option, painter, look);
        case PE_IndicatorTabClose:
            if (widget && Terminal::owns(widget->parentWidget())) {
                return Terminal::drawClose(option, painter, widget);
            }
            break;
        case PE_PanelTipLabel:
            return box(painter, option->rect, option->palette.color(QPalette::ToolTipBase), faded(option->palette.color(QPalette::ToolTipText), .2));
        case PE_PanelMenu:
            return box(painter, option->rect, option->palette.color(QPalette::Window), look.layer(.2));
        case PE_Frame: {
            const auto frame = qstyleoption_cast<const QStyleOptionFrame *>(option);
            const bool list = qobject_cast<const QAbstractItemView *>(widget);
            const bool someSides = widget && (widget->property("_breeze_borders_sides").isValid() || widget->property("_kde_side_panel_view").toBool());
            if (frame && !someSides) {
                if (option->state & (State_Sunken | State_Raised)) {
                    // A list shows where the focus is by its selected row.
                    box(painter, option->rect, option->palette.color(QPalette::Base), list ? look.layer(.12) : fieldLine(look));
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
                    box(painter, item->rect, look.layer(item->state & State_Sunken ? .16 : .09));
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
        case CE_ProgressBar:
            // Breeze also knows how to show progress of unknown length.
            if (const auto bar = qstyleoption_cast<const QStyleOptionProgressBar *>(option); bar && bar->maximum > bar->minimum) {
                box(painter, proxy()->subElementRect(SE_ProgressBarGroove, bar, widget), look.layer(.12));
                box(painter, proxy()->subElementRect(SE_ProgressBarContents, bar, widget), look.accent);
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
            if (const auto tab = qstyleoption_cast<const QStyleOptionTab *>(option); tab && look.enabled && !(tab->state & State_Selected)) {
                QStyleOptionTab quiet(*tab);
                quiet.palette.setColor(QPalette::WindowText, faded(look.text, look.hover ? .9 : .65));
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
        case CT_TabBarTab:
            if (const auto tab = qstyleoption_cast<const QStyleOptionTab *>(option); tab && Terminal::owns(widget)) {
                return Terminal::tabSize(tab, widget);
            } else if (tab && besideContent(tab->shape, QTabBar::RoundedNorth, QTabBar::TriangularNorth)) {
                result.rwidth() += int(Slant);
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
        box(painter, rect, look.field, fieldLine(look));
    }

    static void button(const QStyleOption *option, QPainter *painter, const Look &look)
    {
        const auto details = qstyleoption_cast<const QStyleOptionButton *>(option);
        const QRectF rect = option->rect;
        if (details && isMain(details) && look.enabled) {
            const QColor fill = look.down ? look.accent.darker(115) : look.hover ? look.accent.lighter(110) : look.accent;
            shape(painter, {rect.topLeft(), rect.topRight(), {rect.right(), rect.bottom() - Cut}, {rect.right() - Cut, rect.bottom()}, rect.bottomLeft()}, fill);
            if (look.keyboard) {
                painter->fillRect(QRectF(rect.left(), rect.bottom() - 2, rect.width() - Cut, 2), look.text);
            }
        } else {
            toolButton(rect, painter, look, details && details->features & QStyleOptionButton::Flat);
        }
    }

    static void toolButton(const QRectF &rect, QPainter *painter, const Look &look, bool flat)
    {
        QColor fill = look.layer(look.down ? .18 : look.hover ? .1 : flat ? 0 : .05);
        QColor line = flat ? QColor(Qt::transparent) : look.layer(look.hover ? .3 : .2);
        if (look.on) {
            fill = faded(look.accent, look.hover ? .3 : .22);
            line = faded(look.accent, .6);
        }
        if (look.keyboard) {
            line = look.accent;
        }
        box(painter, rect, fill, line);
    }

    static void checkBox(const QRectF &area, QPainter *painter, const Look &look, bool partial)
    {
        const qreal size = qMin(18., qMin(area.width(), area.height()));
        QRectF rect(0, 0, size, size);
        rect.moveCenter(area.center());
        const bool filled = look.on || partial;
        box(painter, rect.toRect(), filled ? look.accent : look.field,
            look.keyboard ? look.text : look.hover ? look.accent : filled ? Qt::transparent : look.layer(.36));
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
            box(painter, item.rect, look.accent);
            for (const auto role : {QPalette::WindowText, QPalette::ButtonText, QPalette::Text}) {
                item.palette.setColor(role, look.onAccent);
            }
            // A mark has to stand out from the highlight.
            std::swap(look.accent, look.onAccent);
            look.field = Qt::transparent;
            look.text = look.accent;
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

    static void viewItem(const QStyleOption *option, QPainter *painter, const Look &look, const QWidget *widget)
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
        painter->fillRect(option->rect, selected ? (look.hover ? highlight.lighter(108) : highlight) : look.layer(.07));
    }

    // The open tab has a slanted end and a line in the accent colour. Tabs beside or below their
    // page stay square, with the line next to the page.
    static void tabShape(const QStyleOptionTab *tab, QPainter *painter, const Look &look)
    {
        const bool selected = tab->state & State_Selected;
        if (!selected && !look.hover) {
            return;
        }
        const QRectF rect = tab->rect;
        const QColor fill = look.layer(selected ? .08 : .04);
        constexpr qreal thick = 2;
        if (besideContent(tab->shape, QTabBar::RoundedNorth, QTabBar::TriangularNorth)) {
            const bool mirrored = tab->direction == Qt::RightToLeft;
            const qreal from = mirrored ? rect.right() : rect.left(), to = mirrored ? rect.left() : rect.right();
            const qreal slant = mirrored ? Slant : -Slant;
            shape(painter, {{from, rect.top()}, {to + slant, rect.top()}, {to, rect.bottom()}, {from, rect.bottom()}}, fill);
            if (selected) {
                painter->fillRect(QRectF(QPointF(from, rect.top()), QPointF(to + slant, rect.top() + thick)).normalized(), look.accent);
            }
            return;
        }
        painter->fillRect(rect, fill);
        if (!selected) {
            return;
        }
        if (besideContent(tab->shape, QTabBar::RoundedSouth, QTabBar::TriangularSouth)) {
            painter->fillRect(QRectF(rect.left(), rect.top(), rect.width(), thick), look.accent);
        } else if (besideContent(tab->shape, QTabBar::RoundedWest, QTabBar::TriangularWest)) {
            painter->fillRect(QRectF(rect.right() - thick, rect.top(), thick, rect.height()), look.accent);
        } else {
            painter->fillRect(QRectF(rect.left(), rect.top(), thick, rect.height()), look.accent);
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
            box(painter, groove, look.layer(.16));
            // The filled part runs from the lowest value to the handle.
            if (horizontal) {
                slider->upsideDown ? groove.setLeft(handle.center().x()) : groove.setRight(handle.center().x());
            } else {
                slider->upsideDown ? groove.setTop(handle.center().y()) : groove.setBottom(handle.center().y());
            }
            box(painter, groove, look.accent);
        }
        if (slider->subControls & SC_SliderHandle) {
            const bool active = look.enabled && slider->activeSubControls & SC_SliderHandle;
            QRectF knob(0, 0, 14, 14);
            knob.moveCenter(handle.center());
            knob = knob.toRect();
            if (active || look.keyboard) {
                box(painter, knob.adjusted(-3, -3, 3, 3), faded(look.accent, look.down ? .4 : .25));
            }
            // Opaque underneath, so the groove does not show through a disabled handle.
            box(painter, knob, slider->palette.color(QPalette::Window));
            box(painter, knob, look.accent);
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
        box(painter, rect, dragged ? look.accent : look.layer(over ? .5 : look.hover ? .38 : .26));
    }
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
