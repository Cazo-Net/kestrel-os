// The window of KCalc as Valcon shows it: one row at the top in place of the menus, the numbers in a lit card, and
// keys that say by their look what they are for. What the keys do is KCalc's own, in kcalc.cpp.
// SPDX-License-Identifier: GPL-3.0-or-later
#include "kcalc.h"
#include "kcalc_const_menu.h"
#include "kcalc_settings.h"
#include "kcalc_statusbar.h"
#include "look.h"
#include "shape.h"

#include <KActionCollection>
#include <KHelpMenu>
#include <KLocalizedString>
#include <QBoxLayout>
#include <QButtonGroup>
#include <QGridLayout>
#include <QMenu>
#include <QMenuBar>
#include <QPainter>
#include <QTimer>
#include <QToolButton>

namespace
{
constexpr int Edge = 14, Gap = 8, HistoryWidth = 270;

// What the ways to calculate are chosen in: one row, the open one lit.
class Track : public QWidget
{
protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter painter(this);
        painter.setRenderHint(QPainter::Antialiasing);
        painter.setPen(QPen(Look::tint(.11), 1));
        painter.setBrush(Look::tint(.04));
        painter.drawPath(Shape::outline(QRectF(rect()).adjusted(.5, .5, -.5, -.5), 10, 12));
    }
};

QToolButton *iconButton(const QString &icon, const QString &name)
{
    auto button = new QToolButton;
    button->setAutoRaise(true);
    button->setIcon(QIcon::fromTheme(icon));
    button->setToolTip(name);
    button->setAccessibleName(name);
    button->setFixedSize(34, 34);
    return button;
}

QWidget *strip(const QList<QAbstractButton *> &keys)
{
    auto widget = new QWidget;
    auto row = Look::row(6);
    widget->setLayout(row);
    for (QAbstractButton *key : keys) {
        static_cast<KCalcButton *>(key)->setKind(KCalcButton::Small);
        key->setFixedHeight(34);
        row->addWidget(key, 1);
    }
    return widget;
}
}

void KCalculator::dress()
{
    menuBar()->hide();
    statusBar()->hide(); // the card says the same
    // Without the menus their keys work only for actions of the window itself
    addActions(actionCollection()->actions());

    auto header = new QWidget;
    auto top = Look::row(Gap);
    header->setLayout(top);
    auto track = new Track;
    auto modes = Look::row(2);
    modes->setContentsMargins(3, 3, 3, 3);
    track->setLayout(modes);
    const QList<std::pair<KToggleAction *, QString>> ways{{action_mode_simple_, i18n("Simple")},
                                                          {action_mode_science_, i18n("Science")},
                                                          {action_mode_statistic_, i18n("Statistics")},
                                                          {action_mode_numeral_, i18n("Programmer")}};
    for (const auto &[action, name] : ways) {
        auto button = new QToolButton;
        button->setText(name);
        button->setAutoRaise(true);
        button->setCheckable(true);
        button->setMinimumHeight(28);
        button->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
        modes->addWidget(button);
        connect(button, &QToolButton::clicked, action, [button, action = action] {
            action->trigger();
            button->setChecked(action->isChecked());
        });
        connect(action, &QAction::toggled, button, &QToolButton::setChecked);
    }
    top->addWidget(track, 1);

    auto past = iconButton(QStringLiteral("view-history"), i18n("History"));
    past->setCheckable(true);
    connect(past, &QToolButton::clicked, action_history_show_, &QAction::trigger);
    connect(action_history_show_, &QAction::toggled, past, &QToolButton::setChecked);
    past->setChecked(action_history_show_->isChecked());
    top->addWidget(past);

    auto more = iconButton(QStringLiteral("application-menu"), i18n("Menu"));
    more->setPopupMode(QToolButton::InstantPopup);
    more->setStyleSheet({});
    auto menu = new QMenu(more);
    more->setMenu(menu);
    connect(menu, &QMenu::aboutToShow, this, [this, menu] {
        menu->clear();
        const auto add = [this, menu](std::initializer_list<const char *> names) {
            for (const char *name : names) {
                if (QAction *action = actionCollection()->action(QLatin1String(name)); action && action->isEnabled()) {
                    menu->addAction(action);
                }
            }
            menu->addSeparator();
        };
        add({"edit_undo", "edit_redo", "edit_cut", "edit_copy", "edit_paste"});
        if (constants_menu_) {
            menu->addMenu(constants_menu_);
        }
        add({"show_constants", "show_bitset", "show_history"});
        add({"options_configure_keybinding", "options_configure"});
        add({"help_contents", "help_about_app", "help_about_kde", "file_quit"});
    });
    top->addWidget(more);
    firstVerticalLayout->insertWidget(0, header);

    // The card with the numbers
    frame->hide();
    line->hide();
    DisplayLayout->setContentsMargins(20, 12, 20, 14);
    for (QLabel *label : {shift_label, base_label, angle_units_label, memory_label}) {
        label->setFont(Look::font(Look::Note));
        label->setMinimumWidth(0);
        label->setForegroundRole(QPalette::Highlight);
    }
    input_display->setStyleSheet({});
    input_display->setFrame(false);
    QPalette clear = input_display->palette();
    clear.setColor(QPalette::Base, Qt::transparent);
    input_display->setPalette(clear);
    input_display->setFont(Look::font(Look::Heading));
    calc_display->setStyleSheet({});
    connect(input_display, &QLineEdit::textChanged, calc_display, qOverload<>(&QWidget::update));

    // The keys. All of them stay, in an order that has the common ones in the usual places.
    const auto grid = [](QWidget *pad, int columns, const QList<QWidget *> &keys) {
        auto layout = static_cast<QGridLayout *>(pad->layout());
        layout->setContentsMargins(0, 0, 0, 0);
        layout->setSpacing(Gap);
        for (int i = 0; i < 12; ++i) {
            layout->setColumnStretch(i, i < columns);
            layout->setRowStretch(i, i < 5);
            layout->setColumnMinimumWidth(i, 0);
            layout->setRowMinimumHeight(i, 0);
        }
        for (int i = 0; i < keys.size(); ++i) {
            layout->addWidget(keys[i], i / columns, i % columns);
        }
    };
    grid(numericPad, 4, {pbAllClear, pbClear, pbBackspace, pbDivision, pb7, pb8, pb9, pbMultiplication, pb4, pb5, pb6, pbMinus,
                         pb1, pb2, pb3, pbPlus, pbPlusMinus, pb0, pbPeriod, pbEqual});
    for (QAbstractButton *key : num_button_group_->buttons()) {
        static_cast<KCalcButton *>(key)->setKind(KCalcButton::Number);
    }
    pbPeriod->setKind(KCalcButton::Number);
    for (KCalcButton *key : {pbDivision, pbMultiplication, pbMinus, pbPlus}) {
        key->setKind(KCalcButton::Operator);
    }
    pbEqual->setKind(KCalcButton::Result);

    m_statStrip = strip({pbNData, pbMean, pbSd, pbMed, pbDat, pbCSt});
    m_hexStrip = strip({pbA, pbB, pbC, pbD, pbE, pbF});
    m_constStrip = strip({pbC1, pbC2, pbC3, pbC4, pbC5, pbC6});
    m_memoryStrip = strip({pbParenOpen, pbParenClose, pbPercent, pbMemClear, pbMemRecall, pbMemPlusMinus, pbMemStore});
    rightPad->hide();
    const auto rows = firstVerticalLayout->children();
    for (QObject *row : rows) {
        if (auto layout = qobject_cast<QHBoxLayout *>(row)) {
            layout->setContentsMargins(0, 0, 0, 0);
            layout->setSpacing(layout->indexOf(leftPad) < 0 ? Gap : 16);
        }
    }
    int at = firstVerticalLayout->count() - 1; // above the large keys
    for (QWidget *row : {m_statStrip, m_constStrip, m_hexStrip, m_memoryStrip}) {
        firstVerticalLayout->insertWidget(at++, row);
    }

    // What was calculated before, in a card of its own
    m_history = new Card;
    auto side = Look::column(Gap);
    side->setContentsMargins(16, 10, 16, 14);
    m_history->setLayout(side);
    auto heading = Look::row(Gap);
    heading->addWidget(Look::label(i18n("History"), Look::Heading), 1);
    auto wipe = iconButton(QStringLiteral("edit-clear-history"), i18n("Clear the history"));
    connect(wipe, &QToolButton::clicked, calc_history, &KCalcHistory::clearHistory);
    heading->addWidget(wipe);
    side->addLayout(heading);
    side->addWidget(calc_history, 1);
    calc_history->setFrameShape(QFrame::NoFrame);
    m_history->setFixedWidth(HistoryWidth);
    auto whole = static_cast<QBoxLayout *>(centralWidget()->layout());
    whole->addWidget(m_history);
    whole->setContentsMargins(Edge, Edge - 4, Edge, Edge);
    whole->setSpacing(12);
    whole->setStretch(0, 1);
    firstVerticalLayout->setSpacing(10);
    m_history->setVisible(action_history_show_->isChecked());
    setPlainCaption(i18n("Calculator"));
}

// Which keys a way to calculate has, and how wide its window is.
void KCalculator::arrange()
{
    const auto mode = KCalcSettings::calculatorMode();
    const bool simple = mode == KCalcSettings::EnumCalculatorMode::simple, numeral = mode == KCalcSettings::EnumCalculatorMode::numeral;
    pbBackspace->show();
    pbPercent->show();
    m_statStrip->setVisible(mode == KCalcSettings::EnumCalculatorMode::statistics);
    m_hexStrip->setVisible(numeral);
    m_constStrip->setVisible(action_constants_show_->isChecked());

    QList<QWidget *> keys;
    if (numeral) {
        keys = {pbShift, nullptr, pbMod, pbAND, pbOR, pbXOR, pbLsh, pbRsh, pbCmp, pbReci, pbFactorial, pbEE, pbSquare, pbPower, pbSqrt};
    } else {
        keys = {pbShift, pbHyp, pbMod, pbSin, pbCos, pbTan, pbLog, pbLn, pbI, pbSquare, pbPower, pbSqrt, pbReci, pbFactorial, pbEE};
    }
    auto layout = static_cast<QGridLayout *>(leftPad->layout());
    layout->setContentsMargins(0, 0, 0, 0);
    layout->setSpacing(Gap);
    for (int i = 0; i < 12; ++i) {
        layout->setColumnStretch(i, i < 3);
        layout->setRowStretch(i, i < 5);
        layout->setColumnMinimumWidth(i, 0);
        layout->setRowMinimumHeight(i, 0);
    }
    for (int i = 0; i < keys.size(); ++i) {
        if (keys[i]) {
            layout->addWidget(keys[i], i / 3, i % 3, 1, numeral && i == 0 ? 2 : 1);
        }
    }
    fitWindow(QSize(simple ? 420 : 760, simple ? 590 : mode == KCalcSettings::EnumCalculatorMode::science ? 590 : 640));
}

void KCalculator::fitWindow(QSize size)
{
    if (is_still_in_launch_ && KCalcSettings::self()->config()->hasGroup(QStringLiteral("KCalcMainWindow"))) {
        return; // it opens as it was closed
    }
    if (action_history_show_->isChecked()) {
        size.rwidth() += HistoryWidth + 12;
    }
    if (mBitset->isVisibleTo(this)) {
        size.rheight() += 90;
    }
    QTimer::singleShot(0, this, [this, size] {
        if (!isMaximized() && !isFullScreen()) {
            resize(size.expandedTo(minimumSizeHint()));
        }
    });
}

void KCalculator::setHistoryVisible(bool visible)
{
    if (!m_history || m_history->isVisibleTo(centralWidget()) == visible) {
        return;
    }
    const int wide = width() + (visible ? 1 : -1) * (HistoryWidth + 12);
    m_history->setVisible(visible);
    if (!is_still_in_launch_ && !isMaximized() && !isFullScreen()) {
        QTimer::singleShot(0, this, [this, wide] {
            resize(wide, height());
        });
    }
}

/** A color that the user chose in the settings, or none, and then the theme's counts. */
QColor KCalculator::chosen(const QString &setting)
{
    const KConfigSkeletonItem *item = KCalcSettings::self()->findItem(setting);
    return item && !item->isDefault() ? item->property().value<QColor>() : QColor();
}
