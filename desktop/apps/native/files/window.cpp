#include "window.h"

#include "details.h"
#include "facts.h"
#include "look.h"
#include "places.h"
#include "settings.h"
#include "terminal.h"

#include <KApplicationTrader>
#include <KFileItemActions>
#include <KFileItemListProperties>
#include <KFilePlacesModel>
#include <KIO/CopyJob>
#include <KIO/DeleteOrTrashJob>
#include <KIO/DropJob>
#include <KIO/FileSystemFreeSpaceJob>
#include <KIO/FileUndoManager>
#include <KIO/Global>
#include <KIO/JobUiDelegate>
#include <KIO/JobUiDelegateFactory>
#include <KIO/OpenUrlJob>
#include <KIO/Paste>
#include <KIO/PasteJob>
#include <KIO/RenameFileDialog>
#include <KIO/RestoreJob>
#include <KJobWidgets>
#include <KNewFileMenu>
#include <KPropertiesDialog>
#include <KProtocolManager>
#include <KTerminalLauncherJob>
#include <KUrlNavigator>
#include <KWindowSystem>
#include <QActionGroup>
#include <QApplication>
#include <QBoxLayout>
#include <QClipboard>
#include <QCloseEvent>
#include <QDialog>
#include <QDir>
#include <QFileInfo>
#include <QMenu>
#include <QMessageBox>
#include <QMimeData>
#include <QMimeDatabase>
#include <QPainter>
#include <QProcess>
#include <QStackedWidget>
#include <QTabBar>
#include <QTimer>
#include <QToolButton>
#include <QWindow>

using namespace std::chrono_literals;
using Ask = KIO::AskUserActionInterface;

static const int WIDE = 900, MIDDLE = 620;	// from these widths on there is room for the details, and for the places
static const int MANY = 8;	// so many files open at once without a question
static const QString DESKTOP_FILE = QStringLiteral("valcon-files");

static QList<Window *> s_windows;

// The last thing that someone did, while it goes on. And that same job, when "Undo" waits for it
static QPointer<KJob> s_latest, s_unwanted;

/** Whether these files can go to the trash. A server has none, so that Delete asks there to delete them for good. */
static bool hasTrash(const Pane *pane, const KFileItemListProperties &files)
{
	return !pane->isTrash() && files.isLocal();
}

// A tab

Tab::Tab(QWidget *parent)
	: QSplitter(parent)
{
	setChildrenCollapsible(false);
	setHandleWidth(1);
	add();
}

Pane *Tab::add()
{
	auto *pane = new Pane(this);
	addWidget(pane);
	setStretchFactor(count() - 1, 1);
	setActive(m_active ? m_active.data() : pane);
	return pane;
}

QList<Pane *> Tab::panes() const
{
	QList<Pane *> all;
	for (int i = 0; i < count(); ++i)
		all += static_cast<Pane *>(widget(i));
	return all;
}

Pane *Tab::pane() const
{
	return m_active;
}

Pane *Tab::other() const
{
	for (Pane *p : panes()) {
		if (p != m_active)
			return p;
	}
	return nullptr;
}

void Tab::setActive(Pane *pane)
{
	m_active = pane;
	const bool two = count() > 1;
	for (Pane *p : panes())
		p->setMark(two, p == pane);
}

void Tab::removeOther()
{
	if (Pane *p = other()) {
		p->hide();
		p->setParent(nullptr);
		p->deleteLater();
		setActive(m_active);
	}
}

// The window

Window::Window(const QUrl &url, const QList<QUrl> &choose)
	: m_model(new KFilePlacesModel(this))
	, m_with(new KFileItemActions(this))
	, m_new(new KNewFileMenu(this))
{
	setAttribute(Qt::WA_DeleteOnClose);
	setContextMenuPolicy(Qt::NoContextMenu);
	setMinimumSize(420, 320);
	Settings settings;
	m_wantsPlaces = settings.value(QStringLiteral("places"), true).toBool();
	m_wantsDetails = settings.value(QStringLiteral("details"), true).toBool();
	m_with->setParentWidget(this);
	m_new->setParentWidget(this);
	connect(m_with, &KFileItemActions::error, this, [this](const QString &message) {
		pane()->notice()->say(message);
	});
	connect(m_model, &KFilePlacesModel::errorMessage, this, [this](const QString &message) {
		pane()->notice()->say(message);
	});
	m_soon.setSingleShot(true);
	connect(&m_soon, &QTimer::timeout, this, &Window::count);

	buildBars();
	buildActions();
	buildMenu();
	resize(settings.value(QStringLiteral("size"), QSize(1120, 680)).toSize());
	const auto sizes = [&settings](const char *name, int usual) {
		return settings.value(QString::fromLatin1(name), usual).toInt();
	};
	const int places = sizes("placesWidth", 190), details = sizes("detailsWidth", 260);
	m_across->setSizes({places, width() - places - details, details});
	arrange();
	s_windows += this;
	openTab(url);
	if (!choose.isEmpty())
		pane()->go(url, choose);
	connect(QApplication::clipboard(), &QClipboard::dataChanged, this, &Window::clipboard);
	clipboard();
}

Window::~Window()
{
	s_windows.removeOne(this);
	delete m_terminal;
}

QList<Window *> Window::all()
{
	return s_windows;
}

Tab *Window::tab() const
{
	return static_cast<Tab *>(m_tabs->currentWidget());
}

Pane *Window::pane() const
{
	return tab()->pane();
}

int Window::tabs() const
{
	return m_bar->count();
}

Details *Window::details() const
{
	return m_details;
}

Terminal *Window::terminal() const
{
	return m_terminal;
}

Places *Window::places() const
{
	return m_places;
}

QAction *Window::action(const QString &name) const
{
	return m_actions.value(name);
}

void Window::eachPane(const std::function<void(Pane *)> &then)
{
	for (Window *w : std::as_const(s_windows)) {
		for (int i = 0; i < w->m_tabs->count(); ++i) {
			for (Pane *p : static_cast<Tab *>(w->m_tabs->widget(i))->panes())
				then(p);
		}
	}
}

/** The list on the left stands on a ground of its own. */
class Side : public QWidget
{
public:
	using QWidget::QWidget;

protected:
	void paintEvent(QPaintEvent *) override
	{
		QPainter(this).fillRect(rect(), Look::tint(.04));
	}
};

void Window::buildBars()
{
	m_address = new KUrlNavigator(m_model, QUrl(), this);
	m_address->setPlacesSelectorVisible(false);
	m_address->setHomeUrl(QUrl::fromLocalFile(QDir::homePath()));
	m_address->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
	connect(m_address, &KUrlNavigator::urlChanged, this, [this](const QUrl &url) {
		go(url);
		pane()->setFocus();
	});
	connect(m_address, &KUrlNavigator::tabRequested, this, [this](const QUrl &url) {
		openTab(url, false);
	});
	connect(m_address, &KUrlNavigator::urlsDropped, this, [this](const QUrl &folder, QDropEvent *event) {
		drop(event, folder);
	});

	m_places = new Places(m_model);
	connect(m_places, &Places::placeActivated, this, [this](const QUrl &url) {
		go(url);
		pane()->setFocus();
	});
	connect(m_places, &Places::tabRequested, this, [this](const QUrl &url) {
		openTab(url, false);
	});
	connect(m_places, &Places::newWindowRequested, this, [](const QUrl &url) {
		(new Window(url))->show();
	});
	connect(m_places, &Places::urlsDropped, this, [this](const QUrl &folder, QDropEvent *event) {
		drop(event, folder);
	});
	connect(m_places, &Places::leaving, this, [this](const QUrl &disk) {
		const QUrl home = QUrl::fromLocalFile(QDir::homePath());
		eachPane([&](Pane *p) {
			if (disk.isParentOf(p->folder()) || disk.matches(p->folder(), QUrl::StripTrailingSlash))
				p->go(home);
		});
		for (Window *w : std::as_const(s_windows)) {
			if (w->m_terminal)
				w->m_terminal->follow(QDir::homePath());
		}
	});
	auto *side = new Side;
	auto *sideLayout = Look::column(0);
	sideLayout->setContentsMargins(6, 8, 6, 6);
	sideLayout->addWidget(m_places);
	side->setLayout(sideLayout);

	m_bar = new QTabBar;
	m_bar->setDocumentMode(true);
	m_bar->setDrawBase(true);
	m_bar->setExpanding(false);
	m_bar->setTabsClosable(true);
	m_bar->setMovable(true);
	m_bar->setAutoHide(true);
	m_bar->setElideMode(Qt::ElideMiddle);
	m_bar->setAcceptDrops(true);
	m_bar->setChangeCurrentOnDrag(true);
	m_bar->setFocusPolicy(Qt::NoFocus);
	connect(m_bar, &QTabBar::currentChanged, this, &Window::showTab);
	connect(m_bar, &QTabBar::tabCloseRequested, this, &Window::closeTab);
	m_tabs = new QStackedWidget;
	auto *files = new QWidget;
	auto *filesLayout = Look::column(0);
	filesLayout->addWidget(m_bar);
	filesLayout->addWidget(m_tabs, 1);
	files->setLayout(filesLayout);

	m_down = new QSplitter(Qt::Vertical);
	m_down->setHandleWidth(1);
	m_down->setChildrenCollapsible(false);
	m_down->addWidget(files);
	m_down->setStretchFactor(0, 1);

	m_details = new Details;
	connect(m_details, &Details::analyze, this, [this](const QString &path) {
		analyze({path});
	});

	m_across = new QSplitter;
	m_across->setHandleWidth(1);
	m_across->setChildrenCollapsible(false);
	m_across->addWidget(side);
	m_across->addWidget(m_down);
	m_across->addWidget(m_details);
	m_across->setStretchFactor(1, 1);

	m_count = Look::label({}, Look::Note);
	m_free = Look::label({}, Look::Note);
	for (QLabel *l : {m_count, m_free})
		l->setWordWrap(false);
	m_count->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Preferred);
}

QAction *Window::add(const QString &name, const QString &text, const QString &icon, const QList<QKeySequence> &keys, std::function<void()> then, bool files)
{
	auto *a = new QAction(icon.isEmpty() ? QIcon() : QIcon::fromTheme(icon), text, this);
	a->setObjectName(name);
	a->setShortcuts(keys);
	connect(a, &QAction::triggered, this, [then = std::move(then)] {
		then();
	});
	if (files) {	// not while someone types in the terminal: Shift+Del there must not mean a file here
		a->setShortcutContext(Qt::WidgetWithChildrenShortcut);
		m_tabs->addAction(a);
	} else {
		addAction(a);
	}
	m_actions.insert(name, a);
	return a;
}

void Window::buildActions()
{
	const auto s = [](const char *text) {
		return QString::fromUtf8(text);
	};
	const auto key = [](const char *text) {
		return QKeySequence(QString::fromLatin1(text));
	};
	const QList<QKeySequence> none;

	add(s("back"), s("Back"), s("go-previous"), {key("Alt+Left"), key("Backspace"), QKeySequence(Qt::Key_Back)}, [this] {
		pane()->back();
	});
	add(s("forward"), s("Forward"), s("go-next"), {key("Alt+Right"), QKeySequence(Qt::Key_Forward)}, [this] {
		pane()->forward();
	});
	add(s("up"), s("Folder above"), s("go-up"), {key("Alt+Up")}, [this] {
		pane()->up();
	});
	add(s("home"), s("Home"), s("go-home"), {key("Alt+Home")}, [this] {
		go(QUrl::fromLocalFile(QDir::homePath()));
	});
	add(s("reload"), s("Read again"), s("view-refresh"), {key("F5"), key("Ctrl+R")}, [this] {
		pane()->reload();
	});
	add(s("address"), s("Type an address"), s("edit-entry"), {key("Ctrl+L"), key("F6")}, [this] {
		m_address->setUrlEditable(true);
		m_address->setFocus();
	});
	add(s("find"), s("Search"), s("edit-find"), {key("Ctrl+F")}, [this] {
		if (pane()->isFinding() && !pane()->isSearch() && !pane()->view()->isAncestorOf(QApplication::focusWidget()))
			pane()->endSearch();
		else
			pane()->find();
	});

	add(s("new-window"), s("New window"), s("window-new"), {key("Ctrl+N")}, [this] {
		(new Window(pane()->folder()))->show();
	});
	add(s("new-tab"), s("New tab"), s("tab-new"), {key("Ctrl+T")}, [this] {
		openTab(pane()->folder());
	});
	add(s("close-tab"), s("Close tab"), s("tab-close"), {key("Ctrl+W")}, [this] {
		closeTab(m_bar->currentIndex());
	});
	add(s("reopen-tab"), s("Open the closed tab again"), {}, {key("Ctrl+Shift+T")}, [this] {
		if (!m_closed.isEmpty())
			openTab(m_closed.takeLast());
	});
	add(s("next-tab"), s("Next tab"), {}, {key("Ctrl+Tab"), key("Ctrl+PgDown")}, [this] {
		m_bar->setCurrentIndex((m_bar->currentIndex() + 1) % m_bar->count());
	});
	add(s("previous-tab"), s("Previous tab"), {}, {key("Ctrl+Shift+Tab"), key("Ctrl+PgUp")}, [this] {
		m_bar->setCurrentIndex((m_bar->currentIndex() + m_bar->count() - 1) % m_bar->count());
	});
	add(s("quit"), s("Close all windows"), s("application-exit"), {key("Ctrl+Q")}, [] {
		for (Window *w : QList(s_windows)) {	// not also the one that shows how far a copy is: that would stop it
			if (!w->close())
				return;
		}
	});

	add(s("open"), s("Open"), s("document-open"), none, [this] {
		open(pane()->view()->chosen());
	});
	add(s("open-tab"), s("Open in a new tab"), s("tab-new"), {key("Ctrl+Return")}, [this] {
		for (const KFileItem &item : pane()->view()->chosen()) {
			if (item.isDir())
				openTab(item.targetUrl(), false);
		}
	}, true);
	add(s("open-window"), s("Open in a new window"), s("window-new"), {key("Shift+Return")}, [this] {
		for (const KFileItem &item : pane()->view()->chosen()) {
			if (item.isDir())
				(new Window(item.targetUrl()))->show();
		}
	}, true);
	add(s("show-folder"), s("Show in its folder"), s("document-open-folder"), none, [this] {
		if (const KFileItem item = pane()->view()->current(); !item.isNull())
			pane()->go(KIO::upUrl(item.targetUrl()), {item.targetUrl()});
	});
	add(s("new-folder"), s("New folder …"), s("folder-new"), {key("Ctrl+Shift+N")}, [this] {
		m_new->setWorkingDirectory(pane()->folder());
		m_new->createDirectory();
	});
	add(s("cut"), s("Cut"), s("edit-cut"), {key("Ctrl+X")}, [this] {
		copy(true);
	}, true);
	add(s("copy"), s("Copy"), s("edit-copy"), {key("Ctrl+C"), key("Ctrl+Ins")}, [this] {
		copy(false);
	}, true);
	add(s("copy-path"), s("Copy the path"), s("edit-copy-path"), {key("Ctrl+Shift+C")}, [this] {
		QStringList paths;
		const KFileItemList items = pane()->view()->chosen();
		for (const KFileItem &item : items.isEmpty() ? KFileItemList({folderItem()}) : items)
			paths += item.targetUrl().toDisplayString(QUrl::PreferLocalFile);
		QApplication::clipboard()->setText(paths.join(QLatin1Char('\n')));
	}, true);
	add(s("paste"), s("Paste"), s("edit-paste"), {key("Ctrl+V"), key("Shift+Ins")}, [this] {
		paste(pane()->folder());
	}, true);
	QAction *undo = add(s("undo"), s("Undo"), s("edit-undo"), {key("Ctrl+Z")}, [this] {
		this->undo();
	}, true);
	const auto *manager = KIO::FileUndoManager::self();
	undo->setEnabled(s_latest || manager->isUndoAvailable());
	connect(manager, &KIO::FileUndoManager::undoAvailable, undo, &QAction::setEnabled);
	connect(manager, &KIO::FileUndoManager::undoTextChanged, undo, [undo](const QString &text) {
		undo->setText(text);
	});
	add(s("rename"), s("Rename"), s("edit-rename"), {key("F2")}, [this] {
		rename();
	}, true);
	add(s("trash"), s("Move to the trash"), s("user-trash"), {key("Del")}, [this] {
		remove(false);
	}, true);
	add(s("delete"), s("Delete for good …"), s("edit-delete"), {key("Shift+Del")}, [this] {
		remove(true);
	}, true);
	add(s("restore"), s("Put back"), s("edit-reset"), none, [this] {
		restore();
	});
	add(s("empty-trash"), s("Empty the trash …"), s("trash-empty"), none, [this] {
		erase({}, Ask::EmptyTrash)->start();
	});
	add(s("all"), s("Choose all"), s("edit-select-all"), {key("Ctrl+A")}, [this] {
		pane()->view()->chooseAll();
	}, true);
	add(s("invert"), s("Choose the others instead"), s("edit-select-invert"), {key("Ctrl+Shift+A")}, [this] {
		pane()->view()->invert();
	}, true);
	add(s("properties"), s("Properties"), s("document-properties"), {key("Alt+Return")}, [this] {
		properties();
	}, true);
	add(s("copy-other"), s("Copy to the other side"), s("edit-copy"), {key("Shift+F5")}, [this] {
		toOther(false);
	}, true);
	add(s("move-other"), s("Move to the other side"), s("edit-move"), {key("Shift+F6")}, [this] {
		toOther(true);
	}, true);
	add(s("terminal-here"), s("Open a terminal here"), s("utilities-terminal-symbolic"), {key("Shift+F4")}, [this] {
		const KFileItemList items = pane()->view()->chosen();
		const QUrl folder = items.size() == 1 && items.first().isDir() ? items.first().targetUrl() : pane()->folder();
		if (!folder.isLocalFile()) {
			pane()->notice()->say(QStringLiteral("A terminal can only open in a folder on this computer."));
			return;
		}
		auto *job = new KTerminalLauncherJob(QString(), this);
		job->setWorkingDirectory(folder.toLocalFile());
		job->setUiDelegate(KIO::createDefaultJobUiDelegate(KJobUiDelegate::AutoHandlingEnabled, this));
		job->start();
	});

	// How it looks. These are the same in all windows, and stay.
	auto *modes = new QActionGroup(this);
	const auto mode = [this](FileView::Mode mode) {
		eachPane([mode](Pane *p) {
			if (!p->isSearch())
				p->view()->setMode(mode);
		});
		Settings().setValue(QStringLiteral("table"), mode == FileView::Details);
		changed();
	};
	for (QAction *a : {add(s("tiles"), s("As pictures"), s("view-list-icons"), {key("Ctrl+1")}, [mode] {
						   mode(FileView::Tiles);
					   }),
					   add(s("table"), s("As a list"), s("view-list-details"), {key("Ctrl+2")}, [mode] {
						   mode(FileView::Details);
					   })}) {
		a->setCheckable(true);
		modes->addAction(a);
	}
	const auto zoom = [this](int step) {
		FileView *view = pane()->view();
		view->setZoom(step ? view->zoom() + step : view->mode() == FileView::Tiles ? 2 : 0);
		Q_EMIT view->zoomed();
	};
	add(s("larger"), s("Larger"), s("zoom-in"), {key("Ctrl++"), key("Ctrl+=")}, [zoom] {
		zoom(1);
	});
	add(s("smaller"), s("Smaller"), s("zoom-out"), {key("Ctrl+-")}, [zoom] {
		zoom(-1);
	});
	add(s("usual-size"), s("Usual size"), s("zoom-original"), {key("Ctrl+0")}, [zoom] {
		zoom(0);
	});
	QAction *hidden = add(s("hidden"), s("Show hidden files"), s("view-hidden"), {key("Ctrl+H"), key("Alt+.")}, [this] {
		const bool show = !pane()->model()->showsHidden();
		eachPane([show](Pane *p) {
			p->model()->setShowHidden(show);
		});
		Settings().setValue(QStringLiteral("hidden"), show);
		changed();
	});
	hidden->setCheckable(true);
	QAction *pictures = add(s("pictures"), s("Show what is in pictures and PDFs"), s("view-preview"), none, [this] {
		const bool show = !pane()->view()->showsPictures();
		eachPane([show](Pane *p) {
			p->view()->setShowPictures(show);
		});
		Settings().setValue(QStringLiteral("pictures"), show);
		changed();
	});
	pictures->setCheckable(true);

	m_columns = new QActionGroup(this);
	const struct {
		const char *text;
		int column;
	} columns[] = {{"By name", FolderModel::Name}, {"By size", FolderModel::Size}, {"By date", FolderModel::Modified}, {"By kind", FolderModel::Kind}};
	for (const auto &c : columns) {
		QAction *a = m_columns->addAction(s(c.text));
		a->setCheckable(true);
		a->setData(c.column);
		connect(a, &QAction::triggered, this, [this, column = c.column] {
			sort(column, column == FolderModel::Size || column == FolderModel::Modified ? Qt::DescendingOrder : Qt::AscendingOrder);
		});
	}
	QAction *reverse = add(s("reverse"), s("The other way round"), {}, none, [this] {
		const FolderModel *m = pane()->model();
		sort(m->sortColumn(), m->sortOrder() == Qt::AscendingOrder ? Qt::DescendingOrder : Qt::AscendingOrder);
	});
	reverse->setCheckable(true);

	add(s("split"), s("Two folders side by side"), s("view-split-left-right"), {key("F3")}, [this] {
		split();
	})->setCheckable(true);
	add(s("places"), s("Places"), s("compass"), {key("F9")}, [this] {
		QWidget *side = m_across->widget(0);
		m_wantsPlaces = side->isHidden();
		side->setVisible(m_wantsPlaces);
		Settings().setValue(QStringLiteral("places"), m_wantsPlaces);
		changed();
	})->setCheckable(true);
	add(s("details"), s("Details"), s("documentinfo"), {key("F11")}, [this] {
		m_wantsDetails = m_details->isHidden();
		m_details->setVisible(m_wantsDetails);
		Settings().setValue(QStringLiteral("details"), m_wantsDetails);
		changed();
	})->setCheckable(true);
	add(s("terminal"), s("Terminal below"), s("utilities-terminal-symbolic"), {key("F4")}, [this] {
		showTerminal(!m_terminal || m_terminal->isHidden());
	})->setCheckable(true);

	connect(m_new, &KNewFileMenu::fileCreated, this, [this](const QUrl &url) {
		pane()->chooseLater({url});
	});
	connect(m_new, &KNewFileMenu::directoryCreated, this, [this](const QUrl &url) {
		pane()->chooseLater({url});
	});
	connect(m_new, &KNewFileMenu::selectExistingDir, this, [this](const QUrl &url) {
		pane()->chooseLater({url});
	});
	m_new->setNewFolderShortcutAction(action(s("new-folder")));
}

/** The bar at the top with its menu, and everything put together. */
void Window::buildMenu()
{
	const auto act = [this](const char *name) {
		return action(QString::fromLatin1(name));
	};
	m_menu = new QMenu(this);
	m_menu->addMenu(m_new->menu());
	m_menu->addAction(act("new-window"));
	m_menu->addAction(act("new-tab"));
	m_menu->addAction(act("reopen-tab"));
	m_menu->addSeparator();
	m_menu->addAction(act("undo"));
	m_menu->addAction(act("paste"));
	m_menu->addAction(act("all"));
	m_menu->addAction(act("invert"));
	m_menu->addSeparator();
	QMenu *view = m_menu->addMenu(QIcon::fromTheme(QStringLiteral("view-list-icons")), QStringLiteral("View"));
	view->setObjectName(QStringLiteral("view"));
	for (const char *name : {"tiles", "table", "", "larger", "smaller", "usual-size", "", "hidden", "pictures"})
		*name ? view->addAction(act(name)) : (void)view->addSeparator();
	QMenu *order = m_menu->addMenu(QIcon::fromTheme(QStringLiteral("view-sort")), QStringLiteral("Order"));
	order->setObjectName(QStringLiteral("order"));
	order->addActions(m_columns->actions());
	order->addSeparator();
	order->addAction(act("reverse"));
	m_menu->addSeparator();
	for (const char *name : {"split", "places", "details", "terminal", "", "address", "reload", "terminal-here", "", "quit"})
		*name ? m_menu->addAction(act(name)) : (void)m_menu->addSeparator();
	connect(m_menu, &QMenu::aboutToShow, this, [this] {
		m_new->checkUpToDate();
		m_new->setWorkingDirectory(pane()->folder());
		count();
	});

	auto *bar = Look::row(2);
	bar->setContentsMargins(6, 6, 6, 6);
	const auto button = [&](QAction *a) {
		auto *b = new QToolButton;
		b->setDefaultAction(a);
		b->setAutoRaise(true);
		b->setIconSize({22, 22});
		const QString keys = a->shortcut().toString(QKeySequence::NativeText);
		b->setToolTip(keys.isEmpty() ? a->text() : QStringLiteral("%1 (%2)").arg(a->text(), keys));
		bar->addWidget(b);
		return b;
	};
	for (const char *name : {"back", "forward", "up"})
		button(act(name));
	bar->addSpacing(4);
	bar->addWidget(m_address, 1);
	bar->addSpacing(4);
	for (const char *name : {"find", "tiles", "table", "split", "details"})
		button(act(name));
	auto *more = new QToolButton;
	more->setIcon(QIcon::fromTheme(QStringLiteral("application-menu")));
	more->setIconSize({22, 22});
	more->setAutoRaise(true);
	more->setToolTip(QStringLiteral("Menu"));
	more->setAccessibleName(more->toolTip());
	more->setMenu(m_menu);
	more->setPopupMode(QToolButton::InstantPopup);
	bar->addWidget(more);
	add(QStringLiteral("menu"), QStringLiteral("Menu"), {}, {QKeySequence(Qt::Key_F10)}, [more] {
		more->showMenu();
	});

	auto *status = Look::row(12);
	status->setContentsMargins(12, 5, 12, 5);
	status->addWidget(m_count, 1);
	status->addWidget(m_free);

	auto *all = Look::column(0);
	all->addLayout(bar);
	all->addWidget(new Line);
	all->addWidget(m_across, 1);
	all->addWidget(new Line);
	all->addLayout(status);
	auto *page = new QWidget;
	page->setLayout(all);
	setCentralWidget(page);
}

void Window::apply(Pane *pane)
{
	Settings settings;
	FileView *view = pane->view();
	view->setZoomOf(FileView::Tiles, settings.value(QStringLiteral("tileSize"), 2).toInt());
	view->setZoomOf(FileView::Details, settings.value(QStringLiteral("rowSize"), 0).toInt());
	view->setMode(settings.value(QStringLiteral("table"), false).toBool() ? FileView::Details : FileView::Tiles);
	view->setShowPictures(settings.value(QStringLiteral("pictures"), true).toBool());
	view->sort(settings.value(QStringLiteral("column"), int(FolderModel::Name)).toInt(), settings.value(QStringLiteral("down"), false).toBool() ? Qt::DescendingOrder : Qt::AscendingOrder);
	pane->model()->setShowHidden(settings.value(QStringLiteral("hidden"), false).toBool());
}

void Window::connectPane(Pane *p)
{
	apply(p);
	connect(p, &Pane::touched, this, [this, p] {
		for (int i = 0; i < m_tabs->count(); ++i) {
			auto *t = static_cast<Tab *>(m_tabs->widget(i));
			if (t->panes().contains(p) && t->pane() != p) {
				t->setActive(p);
				if (t == tab())
					moved();
			}
		}
	});
	connect(p, &Pane::moved, this, [this, p] {
		for (int i = 0; i < m_bar->count(); ++i) {
			auto *t = m_bar->tabData(i).value<Tab *>();
			if (t && t->pane() == p)
				m_bar->setTabText(i, p->title().replace(QLatin1Char('&'), QLatin1String("&&")));
		}
		if (p == pane())
			moved();
	});
	connect(p, &Pane::changed, this, [this, p] {
		if (p == pane())
			changed();
	});
	FileView *view = p->view();
	connect(view, &FileView::opened, this, [this, view] {
		open(view->chosen());
	});
	connect(view, &FileView::tabAsked, this, [this](const QUrl &url) {
		openTab(url, false);
	});
	connect(view, &FileView::menuAsked, this, [this](const QPoint &where, bool onFile) {
		QMenu *m = menu(onFile);
		m->setAttribute(Qt::WA_DeleteOnClose);
		m->popup(where);
	});
	connect(view, &FileView::sorted, this, &Window::sort);
	connect(view, &FileView::zoomed, this, [this, view] {
		const FileView::Mode mode = view->mode();
		const int step = view->zoom();
		eachPane([mode, step](Pane *other) {
			other->view()->setZoomOf(mode, step);
		});
		Settings().setValue(mode == FileView::Tiles ? QStringLiteral("tileSize") : QStringLiteral("rowSize"), step);
	});
	connect(view, &FileView::dropped, this, [this, p](QDropEvent *event, const KFileItem &folder) {
		if (!folder.isNull())
			drop(event, folder.targetUrl());
		else if (!p->isSearch())
			drop(event, p->url());
	});
}

// Tabs

Tab *Window::openTab(const QUrl &url, bool show)
{
	auto *t = new Tab;
	connectPane(t->pane());
	m_tabs->addWidget(t);
	QSignalBlocker quiet(m_bar);	// the first tab would be shown before it is complete
	const int i = m_bar->insertTab(m_bar->count() ? m_bar->currentIndex() + 1 : 0, Pane::titleOf(url).replace(QLatin1Char('&'), QLatin1String("&&")));
	m_bar->setTabData(i, QVariant::fromValue(t));
	quiet.unblock();
	if (show || m_bar->count() == 1) {
		m_bar->setCurrentIndex(i);
		showTab(i);
	}
	t->pane()->go(url);
	if (show)
		t->pane()->setFocus();
	return t;
}

void Window::showTab(int index)
{
	auto *t = m_bar->tabData(index).value<Tab *>();
	if (!t || t == m_tabs->currentWidget())
		return;
	m_tabs->setCurrentWidget(t);
	t->pane()->setFocus();
	moved();
}

void Window::closeTab(int index)
{
	if (m_bar->count() < 2) {
		close();
		return;
	}
	auto *t = m_bar->tabData(index).value<Tab *>();
	if (!t)
		return;
	m_closed += t->pane()->url();
	m_bar->removeTab(index);	// shows another one, if this was shown
	m_tabs->removeWidget(t);
	t->deleteLater();
}

void Window::split()
{
	Tab *t = tab();
	if (t->other()) {
		t->removeOther();
		changed();
		return;
	}
	const QUrl url = pane()->folder();
	Pane *p = t->add();
	connectPane(p);
	p->go(url);
	t->setActive(p);
	p->setFocus();
	moved();
}

// What the window says about the folder

/** The active folder is another one. */
void Window::moved()
{
	Pane *p = pane();
	{
		const QSignalBlocker quiet(m_address);
		m_address->setUrlEditable(false);
		m_address->setLocationUrl(p->folder());
	}
	m_places->setUrl(p->folder());
	setWindowTitle(p->title());
	m_new->setWorkingDirectory(p->folder());
	follow();
	freeSpace();
	count();
}

void Window::changed()
{
	m_soon.start(40ms);	// who drags a frame over files chooses them one after another
}

KFileItem Window::folderItem() const
{
	const KFileItem item = pane()->isSearch() ? KFileItem() : pane()->model()->folder();
	return item.isNull() ? KFileItem(pane()->folder(), QStringLiteral("inode/directory"), S_IFDIR) : item;
}

QList<QUrl> Window::chosenUrls() const
{
	return pane()->view()->chosen().urlList();
}

QString Window::summary() const
{
	FolderModel::Count c;
	const KFileItemList items = pane()->view()->chosen();
	if (items.isEmpty())
		c = pane()->model()->count();
	for (const KFileItem &item : items) {
		if (item.isDir()) {
			++c.folders;
		} else {
			++c.files;
			c.bytes += qint64(item.size());
		}
	}
	const auto number = [](int n, const char *one, const char *more) {
		return QStringLiteral("%L1 %2").arg(n).arg(QString::fromLatin1(n == 1 ? one : more));
	};
	QStringList parts;
	if (c.folders)
		parts += number(c.folders, "folder", "folders");
	if (c.files)
		parts += number(c.files, "file", "files");
	if (parts.isEmpty())
		return {};
	QString text = parts.join(QStringLiteral(" and "));
	if (c.files)
		text += QStringLiteral(", %1").arg(Look::size(c.bytes));
	return items.isEmpty() ? text : QStringLiteral("Chosen: %1").arg(text);
}

/** Bring everything up to date that depends on what is chosen. */
void Window::count()
{
	m_soon.stop();
	const Pane *p = pane();
	const KFileItemList items = p->view()->chosen();
	const QString text = summary();
	m_count->setText(text);
	const bool unknown = items.isEmpty() && p->model()->folder().isNull(), busy = p->model()->isBusy();
	if (!m_details->isHidden() && !(unknown && busy))	// more is known in a moment
		m_details->show(items, folderItem(), !text.isEmpty() ? text : busy ? QStringLiteral("…") : unknown && !p->isSearch() ? QString() : QStringLiteral("nothing"));

	const auto enable = [this](const char *name, bool on) {
		action(QString::fromLatin1(name))->setEnabled(on);
	};
	const auto check = [this](const char *name, bool on) {
		action(QString::fromLatin1(name))->setChecked(on);
	};
	const KFileItemListProperties can(items);
	const bool any = !items.isEmpty(), trash = p->isTrash();
	const bool write = KFileItemListProperties(KFileItemList({folderItem()})).supportsWriting() && !trash;
	enable("back", p->canGoBack());
	enable("forward", p->canGoForward());
	enable("up", p->canGoUp());
	enable("reopen-tab", !m_closed.isEmpty());
	enable("cut", any && can.supportsMoving());
	enable("copy", any);
	enable("rename", any && !trash && can.supportsMoving());
	enable("trash", any && (hasTrash(p, can) ? can.supportsMoving() : can.supportsDeleting()));
	enable("delete", any && can.supportsDeleting());
	enable("restore", any && trash);
	enable("new-folder", write);
	m_new->setEnabled(write);
	enable("copy-other", any && tab()->other());
	enable("move-other", any && tab()->other() && can.supportsMoving());
	bool paste = false;
	const QString pasteText = KIO::pasteActionText(QApplication::clipboard()->mimeData(), &paste, folderItem());
	enable("paste", paste && !trash);
	action(QStringLiteral("paste"))->setText(paste && !trash ? pasteText : QStringLiteral("Paste"));

	check(p->view()->mode() == FileView::Tiles ? "tiles" : "table", true);
	check("hidden", p->model()->showsHidden());
	check("pictures", p->view()->showsPictures());
	check("split", tab()->other());
	check("places", !m_across->widget(0)->isHidden());
	check("details", !m_details->isHidden());
	check("terminal", m_terminal && !m_terminal->isHidden());
	for (QAction *a : m_columns->actions())
		a->setChecked(a->data().toInt() == p->model()->sortColumn());
	check("reverse", p->model()->sortOrder() == Qt::DescendingOrder);
}

void Window::freeSpace()
{
	const QUrl folder = pane()->folder();
	if (folder == m_measured)
		return;
	m_measured = folder;
	m_free->clear();
	KIO::FileSystemFreeSpaceJob *job = KIO::fileSystemFreeSpace(folder);
	connect(job, &KJob::result, this, [this, job, folder] {
		if (!job->error() && folder == m_measured)
			m_free->setText(QStringLiteral("%1 free").arg(Look::size(qint64(job->availableSize()))));
	});
}

void Window::sort(int column, Qt::SortOrder order)
{
	eachPane([column, order](Pane *p) {
		p->view()->sort(column, order);
	});
	Settings settings;
	settings.setValue(QStringLiteral("column"), column);
	settings.setValue(QStringLiteral("down"), order == Qt::DescendingOrder);
	changed();
}

bool Window::event(QEvent *event)
{
	// Who chooses a file and presses a key at once must not find that key still off
	if (event->type() == QEvent::ShortcutOverride && m_soon.isActive())
		count();
	return QMainWindow::event(event);
}

/** In a narrow window, the files need the room themselves. */
void Window::arrange()
{
	m_across->widget(0)->setVisible(m_wantsPlaces && width() >= MIDDLE);
	m_details->setVisible(m_wantsDetails && width() >= WIDE);
}

void Window::resizeEvent(QResizeEvent *event)
{
	QMainWindow::resizeEvent(event);
	const int now = event->size().width(), before = event->oldSize().width();
	const bool crossed = (now >= WIDE) != (before >= WIDE) || (now >= MIDDLE) != (before >= MIDDLE);
	if (before > 0 && crossed) {	// not at every step, or a panel that someone opened by hand would close again
		arrange();
		changed();
	}
}

void Window::closeEvent(QCloseEvent *event)
{
	for (const auto *dialog : findChildren<QDialog *>()) {
		if (dialog->isVisible() && dialog->isModal()) {	// the work behind an open question would wait forever
			event->ignore();
			return;
		}
	}
	const QString running = m_terminal ? m_terminal->running() : QString();
	if (!running.isEmpty()) {
		const QString text = QStringLiteral("“%1” is still running in the terminal of this window. If you close the window, it ends.").arg(Look::plain(running, 60));
		if (QMessageBox::question(this, QStringLiteral("Close the window?"), text.toHtmlEscaped(), QMessageBox::Close | QMessageBox::Cancel, QMessageBox::Cancel) != QMessageBox::Close) {
			event->ignore();
			return;
		}
	}
	Settings settings;
	if (!isMaximized() && !isFullScreen())
		settings.setValue(QStringLiteral("size"), size());
	const QList<int> across = m_across->sizes();
	if (across[0])
		settings.setValue(QStringLiteral("placesWidth"), across[0]);
	if (across[2])
		settings.setValue(QStringLiteral("detailsWidth"), across[2]);
	if (m_terminal && !m_terminal->isHidden())
		settings.setValue(QStringLiteral("terminalHeight"), m_down->sizes().at(1));
	QMainWindow::closeEvent(event);
	s_windows.removeOne(this);
	if (m_erasing) {	// without the window, the files would only be deleted in part
		setAttribute(Qt::WA_DeleteOnClose, false);
		delete m_terminal;
	}
}

void Window::raiseHere()
{
	if (isMinimized())
		showNormal();
	show();
	if (QWindow *w = windowHandle()) {
		KWindowSystem::updateStartupId(w);
		KWindowSystem::activateWindow(w);
	}
}

// Going and opening

void Window::go(const QUrl &url)
{
	if (url.isLocalFile()) {
		if (const QFileInfo info(url.toLocalFile()); info.exists() && !info.isDir()) {
			pane()->go(KIO::upUrl(url), {url});
			return;
		}
	} else if (!KProtocolManager::supportsListing(url)) {	// such as the address of a website
		auto *job = new KIO::OpenUrlJob(url);
		job->setUiDelegate(KIO::createDefaultJobUiDelegate(KJobUiDelegate::AutoHandlingEnabled, this));
		job->start();
		moved();
		return;
	}
	pane()->go(url);
}

void Window::open(const KFileItemList &items)
{
	if (items.isEmpty())
		return;
	Notice *notice = pane()->notice();
	if (items.size() > MANY) {
		notice->offer(QStringLiteral("That opens %1 files at once.").arg(items.size()), QStringLiteral("Open them"), [this, items] {
			openHere(items);
		});
		return;
	}
	// A name can pretend to be harmless. Who sees that before the file opens, can still stop
	for (const KFileItem &item : items) {
		if (!item.isRegularFile())
			continue;
		bool local = false;
		const QString path = item.mostLocalUrl(&local).toLocalFile();
		// On a server the name has to do, because reading the file can take a while there
		if (const QStringList odd = local && !item.isSlow() ? Facts::look(path).odd : Facts::oddities(item.name(), {}); !odd.isEmpty()) {
			notice->offer(odd.join(QLatin1Char(' ')), QStringLiteral("Open it anyway"), [this, items] {
				openHere(items);
			});
			return;
		}
	}
	openHere(items);
}

static bool forTheStore(const QString &type)
{
	if (!QMimeDatabase().mimeTypeForName(type).inherits(QStringLiteral("application/x-ms-dos-executable")))
		return false;
	const KService::Ptr with = KApplicationTrader::preferredService(type);	// not if it is Wine, which runs the program
	return with && with->desktopEntryName() == QLatin1String("valcon-store");
}

void Window::openHere(const KFileItemList &items)
{
	KFileItemList files;
	for (const KFileItem &item : items) {
		if (!item.isDir())
			files += item;
		else if (items.size() == 1)
			pane()->go(item.targetUrl());
		else
			openTab(item.targetUrl(), false);
	}
	if (files.size() == 1) {
		const KFileItem item = files.first();
		// KIO asks whether to execute a program for Windows. The store only looks for the same app for Valcon
		if (forTheStore(item.mimetype())) {
			m_with->runPreferredApplications(files);
			return;
		}
		auto *job = new KIO::OpenUrlJob(item.targetUrl(), item.mimetype());
		job->setUiDelegate(KIO::createDefaultJobUiDelegate(KJobUiDelegate::AutoHandlingEnabled, this));
		job->setShowOpenOrExecuteDialog(true);
		job->start();
	} else if (!files.isEmpty()) {
		m_with->runPreferredApplications(files);
	}
}

void Window::analyze(const QStringList &paths)
{
	if (!QProcess::startDetached(QStringLiteral("/usr/bin/valcon-inspector"), paths))
		pane()->notice()->say(QStringLiteral("Valcon Inspector did not start."));
}

void Window::properties()
{
	const KFileItemList items = pane()->view()->chosen();
	KPropertiesDialog::showDialog(items.isEmpty() ? KFileItemList({folderItem()}) : items, this, false);
}

QMenu *Window::menu(bool onFile)
{
	const auto act = [this](const char *name) {
		return action(QString::fromLatin1(name));
	};
	count();
	auto *menu = new QMenu(this);
	Pane *p = pane();
	const KFileItemList items = p->view()->chosen();
	if (!onFile || items.isEmpty()) {
		const KFileItem folder = folderItem();
		if (p->isTrash()) {
			menu->addAction(act("empty-trash"));
		} else {
			m_new->checkUpToDate();
			m_new->setWorkingDirectory(p->folder());
			menu->addMenu(m_new->menu());
			menu->addAction(act("paste"));
			menu->addAction(act("undo"));
		}
		menu->addSeparator();
		menu->addMenu(m_menu->findChild<QMenu *>(QStringLiteral("view")));
		menu->addMenu(m_menu->findChild<QMenu *>(QStringLiteral("order")));
		menu->addAction(act("all"));
		menu->addSeparator();
		if (!p->isTrash() && !p->isSearch()) {
			menu->addAction(act("terminal-here"));
			m_with->setItemListProperties(KFileItemListProperties(KFileItemList({folder})));
			m_with->addActionsTo(menu);
			menu->addSeparator();
		}
		menu->addAction(act("properties"));
		return menu;
	}

	const KFileItemListProperties can(items);
	m_with->setItemListProperties(can);
	if (p->isTrash()) {
		menu->addAction(act("restore"));
		menu->addAction(act("cut"));
		menu->addAction(act("copy"));
		menu->addSeparator();
		menu->addAction(act("delete"));
		menu->addSeparator();
		menu->addAction(act("properties"));
		return menu;
	}
	if (can.isDirectory()) {
		menu->addAction(act("open"));
		menu->addAction(act("open-tab"));
		menu->addAction(act("open-window"));
		if (items.size() == 1)
			menu->addAction(act("terminal-here"));
	}
	if (items.size() == 1 && (p->isSearch() || !p->url().matches(KIO::upUrl(items.first().url()), QUrl::StripTrailingSlash)))
		menu->addAction(act("show-folder"));
	m_with->insertOpenWithActionsTo(nullptr, menu, {DESKTOP_FILE});
	menu->addSeparator();
	menu->addAction(act("cut"));
	menu->addAction(act("copy"));
	menu->addAction(act("copy-path"));
	if (items.size() == 1 && items.first().isDir()) {
		bool enabled = false;
		const QString text = KIO::pasteActionText(QApplication::clipboard()->mimeData(), &enabled, items.first());
		if (enabled) {
			QAction *a = menu->addAction(QIcon::fromTheme(QStringLiteral("edit-paste")), text);
			connect(a, &QAction::triggered, this, [this, url = items.first().targetUrl()] {
				paste(url);
			});
		}
	}
	if (tab()->other()) {
		menu->addAction(act("copy-other"));
		menu->addAction(act("move-other"));
	}
	menu->addAction(act("rename"));
	menu->addSeparator();
	m_with->addActionsTo(menu);
	menu->addSeparator();
	menu->addAction(act(hasTrash(p, can) ? "trash" : "delete"));
	menu->addSeparator();
	menu->addAction(act("properties"));
	return menu;
}

// Work on files. KIO does it, asks before it replaces something, and keeps it for "Undo"

void Window::latest(KJob *job)
{
	const auto offer = [] {
		for (const Window *w : std::as_const(s_windows))
			w->action(QStringLiteral("undo"))->setEnabled(s_latest || KIO::FileUndoManager::self()->isUndoAvailable());
	};
	s_latest = job;
	offer();
	connect(job, &KJob::finished, qApp, [job, offer] {
		if (s_latest == job) {
			s_latest = nullptr;
			offer();
		}
	});
}

void Window::undo()
{
	auto *manager = KIO::FileUndoManager::self();
	if (s_latest) {
		// KIO only knows what is done, so it would undo what was before this
		if (s_unwanted == s_latest)
			return;
		s_unwanted = s_latest;
		connect(s_latest, &KJob::result, this, [this](KJob *job) {
			if (s_unwanted != job || job->error())
				return;
			s_unwanted = nullptr;
			QMetaObject::invokeMethod(this, &Window::undo, Qt::QueuedConnection);
		});
		QTimer::singleShot(2s, this, [this, job = s_latest] {
			if (!job || s_unwanted != job)
				return;
			s_unwanted = nullptr;	// a long copy that vanishes in the end would be a surprise
			pane()->notice()->say(QStringLiteral("The last step is not done yet. You can stop it in its message, or undo it when it is done."));
		});
	} else if (manager->isUndoAvailable()) {
		manager->uiInterface()->setParentWidget(this);
		manager->undo();
	}
}

void Window::copy(bool cut)
{
	const KFileItemList items = pane()->view()->chosen();
	if (items.isEmpty())
		return;
	QMimeData *data = FolderModel::mimeData(items);
	KIO::setClipboardDataCut(data, cut);
	QApplication::clipboard()->setMimeData(data);
}

/** Files that were cut look pale until they are pasted. */
void Window::clipboard()
{
	const QMimeData *data = QApplication::clipboard()->mimeData();
	QSet<QUrl> urls;
	if (data && KIO::isClipboardDataCut(data)) {
		const QList<QUrl> all = data->urls();
		urls = QSet<QUrl>(all.begin(), all.end());
	}
	for (int i = 0; i < m_tabs->count(); ++i) {
		for (Pane *p : static_cast<Tab *>(m_tabs->widget(i))->panes())
			p->model()->setCut(urls);
	}
	changed();
}

void Window::paste(const QUrl &folder)
{
	KIO::PasteJob *job = KIO::paste(QApplication::clipboard()->mimeData(), folder);
	latest(job);
	KJobWidgets::setWindow(job, this);
	job->uiDelegate()->setAutoErrorHandlingEnabled(true);
	QPointer<Pane> p = pane();
	connect(job, &KIO::PasteJob::itemCreated, this, [p](const QUrl &url) {
		if (p)
			p->chooseLater({url});
	});
}

void Window::drop(QDropEvent *event, const QUrl &folder)
{
	KIO::DropJob *job = KIO::drop(event, folder);
	latest(job);
	KJobWidgets::setWindow(job, this);
	job->uiDelegate()->setAutoErrorHandlingEnabled(true);
	QPointer<Pane> p = pane();
	connect(job, &KIO::DropJob::itemCreated, this, [p](const QUrl &url) {
		if (p)
			p->chooseLater({url});
	});
}

/** The job belongs to the window, which stays in the background until it is done. See closeEvent(). */
KJob *Window::erase(const QList<QUrl> &urls, Ask::DeletionType how)
{
	auto *job = new KIO::DeleteOrTrashJob(urls, how, Ask::DefaultConfirmation, this);
	if (how == Ask::Trash)
		latest(job);
	++m_erasing;
	connect(job, &KJob::finished, this, [this] {
		if (!--m_erasing && !testAttribute(Qt::WA_DeleteOnClose))
			deleteLater();
	});
	return job;
}

void Window::remove(bool forGood)
{
	QPointer<Pane> p = pane();
	const KFileItemList items = p->view()->chosen();
	forGood = forGood || !hasTrash(p, KFileItemListProperties(items));
	if (items.isEmpty() || !action(forGood ? QStringLiteral("delete") : QStringLiteral("trash"))->isEnabled())
		return;
	// The file after these is the next one to look at
	int last = -1;
	for (const QModelIndex &i : p->view()->selection()->selectedRows())
		last = std::max(last, i.row());
	const QUrl next = p->model()->item(p->model()->index(last + 1, 0)).url();
	const QList<QUrl> urls = items.urlList();
	KJob *job = erase(urls, forGood ? Ask::Delete : Ask::Trash);
	connect(job, &KJob::result, this, [p, next, urls, job] {
		if (!p || job->error() || !next.isValid())
			return;
		const QList<QUrl> now = p->view()->chosen().urlList();	// the user may have gone on
		if (std::all_of(now.begin(), now.end(), [&urls](const QUrl &url) {
				return urls.contains(url);
			}))
			p->view()->choose({next});
	});
	job->start();
}

void Window::restore()
{
	KIO::RestoreJob *job = KIO::restoreFromTrash(chosenUrls());
	KJobWidgets::setWindow(job, this);
	job->uiDelegate()->setAutoErrorHandlingEnabled(true);
}

void Window::rename()
{
	const KFileItemList items = pane()->view()->chosen();
	if (items.size() < 2) {
		pane()->view()->rename();
		return;
	}
	auto *dialog = new KIO::RenameFileDialog(items, this);
	dialog->setAttribute(Qt::WA_DeleteOnClose);
	QPointer<Pane> p = pane();
	connect(dialog, &KIO::RenameFileDialog::renamingFinished, this, [p](const QList<QUrl> &urls) {
		if (p)
			p->chooseLater(urls);
	});
	dialog->open();
}

void Window::toOther(bool move)
{
	Pane *other = tab()->other();
	const QList<QUrl> urls = chosenUrls();
	if (!other || urls.isEmpty())
		return;
	const QUrl folder = other->folder();
	KIO::CopyJob *job = move ? KIO::move(urls, folder) : KIO::copy(urls, folder);
	KJobWidgets::setWindow(job, this);
	job->uiDelegate()->setAutoErrorHandlingEnabled(true);
	KIO::FileUndoManager::self()->recordCopyJob(job);
	latest(job);
}

// The terminal

void Window::showTerminal(bool show)
{
	const QUrl folder = pane()->folder();
	if (!show) {
		if (m_terminal) {
			Settings().setValue(QStringLiteral("terminalHeight"), m_down->sizes().at(1));
			m_terminal->hide();
		}
		pane()->setFocus();
	} else if (m_terminal) {
		m_terminal->show();
		follow();
		m_terminal->setFocus();
	} else {
		Terminal *t = Terminal::make(m_down);
		if (!t || !t->start(folder.isLocalFile() ? folder.toLocalFile() : QDir::homePath(), [this] {
				if (m_terminal)
					m_terminal->deleteLater();
				m_terminal = nullptr;
				pane()->setFocus();
				changed();
			})) {
			delete t;
			pane()->notice()->say(QStringLiteral("The terminal did not start. It needs the program Konsole."));
			changed();
			return;
		}
		m_terminal = t;
		m_down->addWidget(t);
		const int height = std::max(100, Settings().value(QStringLiteral("terminalHeight"), 200).toInt());
		m_down->setSizes({std::max(100, m_down->height() - height), height});
		t->setFocus();
	}
	changed();
}

void Window::follow()
{
	if (m_terminal && !m_terminal->isHidden() && pane()->folder().isLocalFile())
		m_terminal->follow(pane()->folder().toLocalFile());
}
