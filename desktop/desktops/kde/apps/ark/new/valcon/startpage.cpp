/*
    SPDX-FileCopyrightText: 2026 The Valcon authors

    SPDX-License-Identifier: GPL-2.0-or-later
*/

#include "startpage.h"

#include "look.h"
#include "mainwindow.h"
#include "shape.h"
#include "welcomeview/recentfilesmodel.h"

#include <KAboutData>
#include <KConfigGroup>
#include <KIO/OpenFileManagerWindowJob>
#include <KLocalizedString>
#include <KRecentFilesMenu>
#include <KSharedConfig>

#include <QApplication>
#include <QBoxLayout>
#include <QCheckBox>
#include <QClipboard>
#include <QDesktopServices>
#include <QDir>
#include <QFileInfo>
#include <QKeyEvent>
#include <QListView>
#include <QMenu>
#include <QPainter>
#include <QPushButton>
#include <QStyledItemDelegate>
#include <QToolButton>

static const int WIDEST = 1000, SIDE = 24;
static const int HERO = 192;
static const int ROW = 54, INSIDE = 8;

namespace
{
/** The large card at the top. */
class Hero : public QWidget
{
public:
    Hero(QPushButton *first, QPushButton *second, QToolButton *close)
    {
        setFixedHeight(HERO);
        auto *buttons = Look::row(10);
        buttons->addWidget(first);
        buttons->addWidget(second);
        buttons->addStretch(1);
        auto *top = Look::row(0);
        top->addStretch(1);
        top->addWidget(close);
        auto *down = Look::column(0);
        down->setContentsMargins(32, 12, 12, 26);
        down->addLayout(top);
        down->addStretch(1);
        down->addLayout(buttons);
        setLayout(down);
    }

protected:
    void paintEvent(QPaintEvent *) override
    {
        QPainter p(this);
        const QRectF box(rect());
        Look::card(&p, box, 18, 32);
        p.save();
        p.setRenderHint(QPainter::Antialiasing);
        p.setClipPath(::Shape::outline(box.adjusted(1, 1, -1, -1), 17, 32));
        if (const QPixmap light = Look::light(QStringLiteral("cube"), height(), devicePixelRatioF()); !light.isNull()) {
            p.setOpacity(.3 + .7 * std::clamp((width() - 520) / 260., 0., 1.)); // in a narrow window the words stand on the picture
            p.drawPixmap(QPointF(box.right() - light.deviceIndependentSize().width(), 0), light);
        }
        p.restore();
        const int wide = std::min(460, width() - 80);
        QFont large = Look::font(Look::Title);
        large.setPointSizeF(QApplication::font().pointSizeF() * 2.1);
        p.setFont(large);
        p.setPen(Look::over(1));
        const int line = QFontMetrics(large).height();
        p.drawText(QRect(32, 22, wide, line), Qt::AlignLeft | Qt::AlignVCenter | Qt::TextSingleLine, KAboutData::applicationData().displayName());
        p.setFont(QApplication::font());
        p.setPen(Look::over(.6));
        p.drawText(QRect(32, 26 + line, wide, 48), Qt::AlignLeft | Qt::AlignTop | Qt::TextWordWrap, i18n("Pack files into one, or look into an archive and take out what you need."));
    }
};

/** One archive: its name, where it is, and when it was changed. */
class Row : public QStyledItemDelegate
{
public:
    using QStyledItemDelegate::QStyledItemDelegate;

    QSize sizeHint(const QStyleOptionViewItem &, const QModelIndex &) const override
    {
        return {200, ROW};
    }

    void paint(QPainter *p, const QStyleOptionViewItem &option, const QModelIndex &index) const override
    {
        QStyleOptionViewItem o = option;
        initStyleOption(&o, index);
        o.palette.setBrush(QPalette::HighlightedText, o.palette.brush(QPalette::Text));
        o.showDecorationSelected = true;
        o.viewItemPosition = QStyleOptionViewItem::OnlyOne;
        // the row in use is of interest only to who walks with the keyboard
        if (!(o.state & QStyle::State_HasFocus))
            o.state &= ~QStyle::State_Selected;
        o.widget->style()->drawPrimitive(QStyle::PE_PanelItemViewItem, &o, p, o.widget);

        const QRect inside = o.rect.adjusted(12, 0, -14, 0);
        const int size = 32, left = inside.left() + size + 12;
        o.icon.paint(p, QRect(inside.left(), inside.center().y() - size / 2 + 1, size, size));

        const QString path = index.data(Qt::ToolTipRole).toString();
        QString folder = path, changed;
        if (path.startsWith(QLatin1Char('/'))) {
            const QFileInfo info(path);
            folder = info.path();
            if (folder == QDir::homePath() || folder.startsWith(QDir::homePath() + QLatin1Char('/')))
                folder.replace(0, QDir::homePath().size(), i18n("Home"));
            changed = info.exists() ? QStringLiteral("%1   ·   %2").arg(Look::size(info.size()), Look::moment(info.lastModified())) : i18n("Not there any more");
        }
        const QFont strong = Look::font(Look::Strong), small = Look::font(Look::Note);
        const QFontMetrics name(strong), note(small);
        int right = inside.right();
        p->setFont(small);
        p->setPen(Look::over(.6));
        if (const int wide = note.horizontalAdvance(changed); wide && wide < inside.width() / 2) {
            p->drawText(QRect(right - wide, o.rect.top(), wide + 1, o.rect.height()), Qt::AlignVCenter | Qt::TextSingleLine, changed);
            right -= wide + 16;
        }
        const int wide = right - left, y = o.rect.top() + (o.rect.height() - name.height() - note.height()) / 2;
        p->drawText(QRect(left, y + name.height(), wide, note.height()), Qt::AlignVCenter | Qt::TextSingleLine, note.elidedText(Look::plain(folder), Qt::ElideMiddle, wide));
        p->setFont(strong);
        p->setPen(Look::over(1));
        p->drawText(QRect(left, y, wide, name.height()), Qt::AlignVCenter | Qt::TextSingleLine, name.elidedText(Look::plain(o.text), Qt::ElideMiddle, wide));
    }
};

QPushButton *flat(const QString &icon, const QString &text)
{
    auto *button = new QPushButton(QIcon::fromTheme(icon), text);
    button->setFlat(true);
    return button;
}
}

StartPage::StartPage(MainWindow *mainWindow, QWidget *parent)
    : QScrollArea(parent)
    , m_mainWindow(mainWindow)
    , m_model(new RecentFilesModel(this))
{
    setFrameShape(NoFrame);
    setWidgetResizable(true);
    setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);

    auto *openButton = new QPushButton(QIcon::fromTheme(QStringLiteral("document-open")), i18n("Open Archive..."));
    openButton->setDefault(true);
    auto *newButton = new QPushButton(QIcon::fromTheme(QStringLiteral("document-new")), i18n("New Archive..."));
    connect(openButton, SIGNAL(clicked()), m_mainWindow, SLOT(openArchive()));
    connect(newButton, SIGNAL(clicked()), m_mainWindow, SLOT(newArchive()));
    auto *close = new QToolButton;
    close->setIcon(QIcon::fromTheme(QStringLiteral("window-close")));
    close->setAutoRaise(true);
    close->setToolTip(i18n("Close this page"));
    close->setAccessibleName(close->toolTip());
    connect(close, &QToolButton::clicked, m_mainWindow, &MainWindow::hideWelcomeScreen);

    m_clear = flat(QStringLiteral("edit-clear-history"), i18n("Clear List"));
    KRecentFilesMenu *menu = m_mainWindow->recentFilesMenu();
    connect(m_clear, &QPushButton::clicked, menu, &KRecentFilesMenu::clearRecentFiles);
    connect(menu, &KRecentFilesMenu::recentFilesChanged, this, &StartPage::updateRecent);

    m_recent = new QListView;
    m_recent->setFrameShape(NoFrame);
    m_recent->viewport()->setAutoFillBackground(false);
    m_recent->setModel(m_model);
    m_recent->setItemDelegate(new Row(m_recent));
    m_recent->setEditTriggers(QAbstractItemView::NoEditTriggers);
    m_recent->setVerticalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    m_recent->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    m_recent->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Fixed);
    m_recent->setMouseTracking(true);
    m_recent->viewport()->setCursor(Qt::PointingHandCursor);
    m_recent->setContextMenuPolicy(Qt::CustomContextMenu);
    m_recent->setAccessibleName(i18n("Recent archives"));
    m_recent->installEventFilter(this);
    connect(m_recent, &QListView::clicked, this, &StartPage::open);
    connect(m_recent, &QListView::customContextMenuRequested, this, &StartPage::showMenu);

    m_none = Look::label(i18n("Archives that you open appear here. You can also drop one onto this window."), Look::Normal, true);
    m_none->setAlignment(Qt::AlignCenter);
    m_none->setMinimumHeight(2 * ROW);

    auto *card = new Card;
    auto *cardLayout = Look::column(0);
    cardLayout->setContentsMargins(INSIDE, INSIDE, INSIDE, INSIDE);
    cardLayout->addWidget(m_recent);
    cardLayout->addWidget(m_none);
    card->setLayout(cardLayout);

    auto *heading = Look::row();
    heading->addWidget(Look::label(i18n("Recent archives"), Look::Heading), 1);
    heading->addWidget(m_clear);

    auto *handbook = flat(QStringLiteral("help-contents"), i18n("Handbook"));
    connect(handbook, &QPushButton::clicked, m_mainWindow, &MainWindow::appHelpActivated);
    auto *homepage = flat(QStringLiteral("internet-services"), i18n("Homepage"));
    connect(homepage, &QPushButton::clicked, this, [] {
        QDesktopServices::openUrl(QUrl(KAboutData::applicationData().homepage()));
    });
    auto *onStartup = new QCheckBox(i18n("Show this page when the program starts"));
    KConfigGroup group = KSharedConfig::openConfig()->group(QStringLiteral("General"));
    onStartup->setChecked(group.readEntry("ShowWelcomeScreenOnStartup", true));
    connect(onStartup, &QCheckBox::toggled, this, [group](bool checked) mutable {
        group.writeEntry("ShowWelcomeScreenOnStartup", checked);
    });
    auto *foot = Look::row();
    foot->addWidget(onStartup, 1);
    foot->addWidget(handbook);
    foot->addWidget(homepage);

    auto *page = new QWidget;
    auto *column = Look::column(12);
    column->addWidget(new Hero(openButton, newButton, close));
    column->addSpacing(8);
    column->addLayout(heading);
    column->addWidget(card);
    column->addSpacing(4);
    column->addLayout(foot);
    column->addStretch(1);
    auto *middle = new QWidget;
    middle->setMaximumWidth(WIDEST);
    middle->setLayout(column);
    auto *across = Look::row(0);
    across->setContentsMargins(SIDE, SIDE, SIDE, SIDE);
    across->addStretch(1);
    across->addWidget(middle, 1000);
    across->addStretch(1);
    page->setLayout(across);
    setWidget(page);
    viewport()->setAutoFillBackground(false);
    page->setAutoFillBackground(false);

    updateRecent();
}

void StartPage::updateRecent()
{
    m_model->refresh(m_mainWindow->recentFilesMenu()->recentFiles());
    const int count = m_model->rowCount();
    m_recent->setFixedHeight(count * ROW);
    m_recent->setVisible(count);
    m_none->setVisible(!count);
    m_clear->setEnabled(count);
}

void StartPage::open(const QModelIndex &index)
{
    if (index.isValid())
        m_mainWindow->openUrl(m_model->url(index));
}

bool StartPage::eventFilter(QObject *object, QEvent *event)
{
    if (object == m_recent && event->type() == QEvent::KeyPress) {
        const int key = static_cast<QKeyEvent *>(event)->key();
        if (key == Qt::Key_Return || key == Qt::Key_Enter) {
            open(m_recent->currentIndex());
            return true;
        }
    }
    return QScrollArea::eventFilter(object, event);
}

void StartPage::showMenu(const QPoint &pos)
{
    const QModelIndex index = m_recent->indexAt(pos);
    if (!index.isValid())
        return;
    const QUrl url = m_model->url(index);

    QMenu menu;
    QAction *action = menu.addAction(QIcon::fromTheme(QStringLiteral("edit-copy-path")), i18n("Copy &Location"));
    connect(action, &QAction::triggered, this, [url] {
        qApp->clipboard()->setText(url.toString(QUrl::PreferLocalFile));
    });
    action = menu.addAction(QIcon::fromTheme(QStringLiteral("document-open-folder")), i18n("&Open Containing Folder"));
    action->setEnabled(url.isLocalFile());
    connect(action, &QAction::triggered, this, [url] {
        KIO::highlightInFileManager({url});
    });
    action = menu.addAction(QIcon::fromTheme(QStringLiteral("edit-delete")), i18n("&Remove"));
    connect(action, &QAction::triggered, this, [this, url] {
        m_mainWindow->recentFilesMenu()->removeUrl(url);
        updateRecent();
    });
    menu.exec(m_recent->viewport()->mapToGlobal(pos));
}
