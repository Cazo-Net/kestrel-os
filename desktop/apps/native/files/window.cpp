#include "window.h"

#include "details.h"
#include "facts.h"
#include "look.h"
#include "nearby.h"
#include "network.h"
#include "places.h"
#include "quick.h"
#include "settings.h"
#include "start.h"
#include "terminal.h"
#include "unfinished.h"

#include <KApplicationTrader>
#include <KDirNotify>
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
#include <KUrlComboBox>
#include <KUrlMimeData>
#include <KUrlNavigator>
#include <KWindowSystem>
#include <QActionGroup>
#include <QApplication>
#include <QBoxLayout>
#include <QCheckBox>
#include <QClipboard>
#include <QCloseEvent>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDialog>
#include <QDialogButtonBox>
#include <QDir>
#include <QEventLoopLocker>
#include <QFileInfo>
#include <QMenu>
#include <QMessageBox>
#include <QMimeData>
#include <QMimeDatabase>
#include <QPainter>
#include <QProcess>
#include <QPushButton>
#include <QLineEdit>
#include <QListWidget>
#include <QSlider>
#include <QStackedWidget>
#include <QTabBar>
#include <QTimer>
#include <QToolButton>
#include <QWindow>

#include <cerrno>
#include <sys/stat.h>
#include <unistd.h>
#include <utility>

using namespace std::chrono_literals;
using Ask = KIO::AskUserActionInterface;

static const int WIDE = 900, MIDDLE = 620;	// from these widths on there is room for the details, and for the places
static const int MANY_COPIED = 1000;
static const QString HINT = QStringLiteral("x-kde-passwordManagerHint");
static const int MANY = 8;	// so many files open at once without a question
static const QString DESKTOP_FILE = QStringLiteral("valcon-files");

static QList<Window *> s_windows;

// What was cut and is being moved now
static QPointer<KJob> s_moving;
static QList<QUrl> s_moved;

// The last thing that someone did, while it goes on. And that same job, when "Undo" waits for it
static QPointer<KJob> s_latest, s_unwanted;

/** Whether these files can go to the trash. A server has none, so that Delete asks there to delete them for good. */
static bool hasTrash(const Pane *pane, const KFileItemListProperties &files)
{
	return !pane->isTrash() && files.isLocal();
}

/** Whether all these files are in this folder already. */
static bool areIn(const QList<QUrl> &urls, const QUrl &folder)
{
	return !urls.isEmpty() && std::all_of(urls.begin(), urls.end(), [&folder](const QUrl &url) {
		return KIO::upUrl(url).matches(folder, QUrl::StripTrailingSlash);
	});
}

/**
 * A picture that was copied in a browser comes with a piece of its page, and KDE offers that first: the picture became a
 * web page without a picture. This has the picture first. Nothing if no picture was copied that way.
 */
static QMimeData *pictureFirst(const QMimeData *data)
{
	const QString png = QStringLiteral("image/png"), page = QStringLiteral("text/html");
	if (!data || data->hasUrls() || !data->hasFormat(png) || !data->hasFormat(page))
		return nullptr;
	auto *sorted = new QMimeData;
	for (const QString &kind : {png, QStringLiteral("image/jpeg"), page}) {
		if (data->hasFormat(kind))
			sorted->setData(kind, data->data(kind));
	}
	return sorted;
}

/** Copies beside their originals get a new name without a question, as in other file managers. */
static void nameQuietly(KIO::CopyJob *copy)
{
	Unfinished::watch(copy);
	if (copy->operationMode() != KIO::CopyJob::Move)
		copy->setAutoRename(true);
}

// A tab

Tab::Tab(KFilePlacesModel *places, QWidget *parent)
	: QSplitter(parent), m_places(places)
{
	setChildrenCollapsible(false);
	setHandleWidth(1);
	add();
}

Pane *Tab::add()
{
	auto *pane = new Pane(m_places, this);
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
	: m_model(new PlacesModel(this))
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
		pane()->notice()->say(PlacesModel::plain(message));
	});
	connect(m_model, &KFilePlacesModel::teardownDone, this, [this](const QModelIndex &index, Solid::ErrorType error) {
		if (error == Solid::NoError && index.isValid() && m_model->groupType(index) == KFilePlacesModel::RemovableDevicesType)
			pane()->notice()->say(QStringLiteral("You can take out “%1” now.").arg(Look::plain(m_ejected.isEmpty() ? m_model->text(index) : m_ejected, 60)), false);
	});
	m_soon.setSingleShot(true);
	connect(&m_soon, &QTimer::timeout, this, &Window::count);

	buildBars();
	buildActions();
	buildMenu();
	resize(settings.value(QStringLiteral("size"), QSize(1180, 740)).toSize());
	const auto sizes = [&settings](const char *name, int usual) {
		return settings.value(QString::fromLatin1(name), usual).toInt();
	};
	const int places = sizes("placesWidth", 204 * std::max(11, QApplication::font().pointSize()) / 11), details = sizes("detailsWidth", 280);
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

Quick *Window::quickLook() const
{
	return m_quick;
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

/** The way to the first page, above the list of places, and drawn like one of them. */
class Here : public QToolButton
{
public:
	Here()
	{
		setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
		setFixedHeight(38);
		setAttribute(Qt::WA_Hover);
	}

protected:
	void paintEvent(QPaintEvent *) override
	{
		QPainter p(this);
		QStyleOptionViewItem o;
		o.initFrom(this);
		o.rect = rect();
		o.viewItemPosition = QStyleOptionViewItem::OnlyOne;
		o.showDecorationSelected = true;
		o.palette.setBrush(QPalette::HighlightedText, o.palette.brush(QPalette::Text));	// lit, see Places::color()
		o.state.setFlag(QStyle::State_Selected, isChecked());
		o.state.setFlag(QStyle::State_HasFocus, false);
		if (isChecked() || underMouse())
			style()->drawPrimitive(QStyle::PE_PanelItemViewItem, &o, &p, this);
		icon().paint(&p, QRect(4, (height() - 22) / 2, 22, 22));
		p.setPen(palette().color(QPalette::Text));
		p.setFont(Look::font(Look::Strong));
		p.drawText(rect().adjusted(33, 0, -8, 0), Qt::AlignLeft | Qt::AlignVCenter | Qt::TextSingleLine, p.fontMetrics().elidedText(text(), Qt::ElideRight, width() - 41));
	}
};

/** Holds the name of the first page, where the address of a folder stands otherwise, and looks the same. */
class Address : public QWidget
{
public:
	using QWidget::QWidget;

protected:
	void paintEvent(QPaintEvent *) override
	{
		QPainter p(this);
		QStyleOptionFrame o;
		o.initFrom(this);
		o.lineWidth = 1;
		o.state.setFlag(QStyle::State_MouseOver, false);
		o.state.setFlag(QStyle::State_Sunken, true);
		style()->drawPrimitive(QStyle::PE_PanelLineEdit, &o, &p, this);
	}
};

/** A line between two groups of buttons. */
static QWidget *gap()
{
	auto *w = new QWidget;
	auto *line = Look::row(0);
	line->setContentsMargins(6, 7, 6, 7);
	line->addWidget(new Line(Qt::Vertical));
	w->setLayout(line);
	return w;
}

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
	connect(m_address, &KUrlNavigator::editableStateChanged, this, [this](bool editable) {
		if (!editable && pane()->isStart())
			m_where->setCurrentIndex(1);	// nobody typed an address after all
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
	connect(m_places, &Places::leaving, this, [this](const QUrl &disk, const QString &name) {
		m_ejected = name;	// that of an encrypted disk is not known any more once it is locked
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
	m_here = new Here;
	auto *side = new QWidget;
	auto *sideLayout = Look::column(4);
	sideLayout->setContentsMargins(8, 10, 8, 8);
	sideLayout->addWidget(m_here);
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
		a->setAutoRepeat(false);	// a key held a little too long must not delete the next files, or paste again and again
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
	add(s("start"), s("This computer"), s("computer"), {key("Alt+Shift+Home")}, [this] {
		go(Start::url());
		pane()->setFocus();
	})->setCheckable(true);
	add(s("reload"), s("Read again"), s("view-refresh"), {key("F5"), key("Ctrl+R")}, [this] {
		pane()->reload();
	});
	add(s("address"), s("Type an address"), s("edit-entry"), {key("Ctrl+L"), key("F6")}, [this] {
		m_where->setCurrentIndex(0);
		m_address->setUrlEditable(true);
		m_address->setFocus();
		m_address->editor()->lineEdit()->selectAll();
	});
	add(s("connect"), s("Connect to a network folder …"), s("folder-remote"), {}, [this] {
		connectFolder();
	});
	add(s("find"), s("Search"), s("edit-find"), {key("Ctrl+F")}, [this] {
		if (pane()->isFinding() && !pane()->isSearch() && pane()->field()->hasFocus()) {
			pane()->endSearch();
		} else {
			m_fields->show();	// it can only take the keys once it is there
			pane()->find();
		}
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
	add(s("quick"), s("Quick look"), s("view-preview"), {key("Space")}, [this] {
		quick();
	}, true);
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
	QAction *pictures = add(s("pictures"), s("Show what is in the files"), s("view-preview"), none, [this] {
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

	// What stands on the buttons. The menus say it in full
	const struct {
		const char *name, *text;
	} brief[] = {{"paste", "Paste"}, {"trash", "Delete"}, {"undo", "Undo"}, {"split", "Two folders"}, {"details", "Details"}};
	for (const auto &b : brief)
		action(s(b.name))->setIconText(s(b.text));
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
	for (const char *name : {"start", "split", "places", "details", "terminal", "", "address", "connect", "reload", "terminal-here", "", "quit"})
		*name ? m_menu->addAction(act(name)) : (void)m_menu->addSeparator();
	connect(m_menu, &QMenu::aboutToShow, this, [this] {
		m_new->checkUpToDate();
		m_new->setWorkingDirectory(pane()->folder());
		count();
	});

	// How to get somewhere: the first row
	const auto prepare = [](QToolButton *b) {
		b->setAutoRaise(true);
		b->setIconSize({20, 20});
		b->setMinimumSize(36, 36);
	};
	const auto button = [&](const char *name) {
		QAction *a = act(name);
		const QString keys = a->shortcut().toString(QKeySequence::NativeText);
		a->setToolTip(keys.isEmpty() ? a->text() : QStringLiteral("%1 (%2)").arg(a->text(), keys));
		auto *b = new QToolButton;
		b->setDefaultAction(a);
		prepare(b);
		return b;
	};
	m_here->setDefaultAction(act("start"));
	auto *start = new QToolButton;	// where the address would be, while the first page has none
	start->setText(act("start")->text());
	start->setIcon(act("start")->icon());
	prepare(start);
	start->setToolButtonStyle(Qt::ToolButtonTextBesideIcon);
	start->setToolTip(QStringLiteral("Type an address (Ctrl+L)"));
	connect(start, &QToolButton::clicked, act("address"), &QAction::trigger);
	start->setMinimumHeight(30);
	auto *here = new Address;
	auto *hereLayout = Look::row(0);
	hereLayout->setContentsMargins(4, 4, 4, 4);
	hereLayout->addWidget(start);
	hereLayout->addStretch(1);
	here->setLayout(hereLayout);
	auto *path = new Address;
	auto *pathLayout = Look::row(0);
	pathLayout->setContentsMargins(0, 0, 0, 0);
	pathLayout->addWidget(m_address);
	path->setLayout(pathLayout);
	m_where = new QStackedWidget;
	m_where->addWidget(path);
	m_where->addWidget(here);
	m_where->setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
	m_fields = new QStackedWidget;
	m_fields->setSizePolicy(QSizePolicy::Preferred, QSizePolicy::Fixed);
	for (QStackedWidget *w : {m_where, m_fields})
		w->setFixedHeight(std::max(38, m_address->sizeHint().height()));

	auto *bar = Look::row(2);
	bar->setContentsMargins(8, 8, 10, 6);
	for (const char *name : {"back", "forward", "up", "reload"})
		bar->addWidget(button(name));
	bar->addSpacing(6);
	bar->addWidget(m_where, 5);
	bar->addSpacing(6);
	bar->addWidget(m_fields, 2);

	// What to do with files: the second row
	auto *commands = Look::row(2);
	commands->setContentsMargins(8, 0, 10, 8);
	const auto menuButton = [&](const char *text, const char *icon, QMenu *menu) {
		auto *b = new QToolButton;
		b->setText(QString::fromLatin1(text));
		b->setIcon(QIcon::fromTheme(QString::fromLatin1(icon)));
		prepare(b);
		b->setToolTip(b->text());
		b->setMenu(menu);
		b->setPopupMode(QToolButton::InstantPopup);
		commands->addWidget(b);
		return b;
	};
	auto *make = menuButton("New", "list-add", m_new->menu());
	make->setObjectName(QStringLiteral("new"));
	make->setAutoRaise(false);
	m_named = {make};
	connect(m_new->menu(), &QMenu::aboutToShow, this, [this] {
		m_new->checkUpToDate();
		m_new->setWorkingDirectory(pane()->folder());
	});
	commands->addWidget(gap());
	for (const char *name : {"cut", "copy", "paste", "rename", "trash"}) {
		m_named += button(name);
		commands->addWidget(m_named.last());
	}
	commands->addWidget(gap());
	for (QToolButton *b : {menuButton("Order", "view-sort", order), menuButton("View", "view-list-icons", view)}) {
		b->setProperty("folder", true);
		m_named += b;
	}
	commands->addStretch(1);
	for (const char *name : {"split", "details"}) {
		m_spare += button(name);
		commands->addWidget(m_spare.last());
	}
	QToolButton *more = menuButton("Menu", "application-menu", m_menu);
	m_commands = new QWidget;
	m_commands->setLayout(commands);
	add(QStringLiteral("menu"), QStringLiteral("Menu"), {}, {QKeySequence(Qt::Key_F10)}, [more] {
		more->showMenu();
	});

	// How much there is, and how large it is shown
	m_zoom = new QSlider(Qt::Horizontal);
	m_zoom->setFixedWidth(110);
	m_zoom->setPageStep(1);
	m_zoom->setFocusPolicy(Qt::NoFocus);
	m_zoom->setAccessibleName(QStringLiteral("Size of the pictures"));
	m_zoom->setToolTip(m_zoom->accessibleName());
	connect(m_zoom, &QSlider::valueChanged, this, [this](int step) {
		FileView *view = pane()->view();
		view->setZoom(step);
		Q_EMIT view->zoomed();
	});
	auto *status = Look::row(4);
	status->setContentsMargins(14, 3, 8, 3);
	status->addWidget(m_count, 1);
	status->addWidget(m_free);
	status->addSpacing(12);
	status->addWidget(m_zoom);
	status->addSpacing(4);
	for (const char *name : {"tiles", "table"}) {
		QToolButton *b = button(name);
		b->setIconSize({18, 18});
		b->setMinimumSize(30, 28);
		status->addWidget(b);
	}

	auto *all = Look::column(0);
	all->addLayout(bar);
	all->addWidget(m_commands);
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
		const bool overview = Network::isOverview(p->url());	// looking for computers takes long
		if (overview)
			offerChanges(p);
		p->setProperty("offered", overview);
	});
	connect(p->model(), &FolderModel::listed, this, [this, p] {	// by then the disks are known, also in a new window
		if (!p->property("offered").toBool())
			offerChanges(p);
		p->setProperty("offered", true);	// not again each time something changes in there
		if (const QUrl url = p->url(); !m_keep.isEmpty() && url.host() == m_keep.host() && url.path() == m_keep.path()) {
			m_keep.clear();
			m_model->keep(p->title(), url.adjusted(QUrl::RemovePassword));
		}
	});
	m_fields->addWidget(p->field());
	connect(p, &Pane::fileAsked, this, [this](const KFileItem &item) {
		open({item});
	});
	connect(p, &Pane::tabAsked, this, [this](const QUrl &url) {
		openTab(url, false);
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
		changed();
	});
	connect(view, &FileView::dropped, this, [this, p](QDropEvent *event, const KFileItem &folder) {
		if (!folder.isNull())
			drop(event, folder.targetUrl());
		else if (!p->isSearch())
			drop(event, p->url());
	});
}

/** A stick with a file system of Linux that was set up on another computer belongs to its administrator. */
void Window::offerChanges(QPointer<Pane> pane)
{
	const QUrl folder = pane->url();
	if (Network::isOverview(folder)) {
		pane->notice()->offer(QStringLiteral("You can look for computers that share folders, or type an address."), QStringLiteral("Connect"), [this] {
			connectFolder();
		});
		return;
	}
	if (const QStringList cut = Unfinished::in(folder); !cut.isEmpty()) {
		const QString text = cut.size() == 1 ? QStringLiteral("“%1” is not complete: its copy was cut off. Copy it again from the original.").arg(Look::plain(cut.first(), 60))
											 : QStringLiteral("%1 files here are not complete: their copy was cut off. Copy them again from the originals.").arg(cut.size());
		pane->notice()->offer(text, cut.size() == 1 ? QStringLiteral("Move it to the trash") : QStringLiteral("Move them to the trash"), [this, folder, cut] {
			QList<QUrl> urls;
			for (const QString &name : cut)
				urls << QUrl::fromLocalFile(folder.toLocalFile() + QLatin1Char('/') + name);
			erase(urls, Ask::Trash)->start();	// what is gone is forgotten by itself
		});
		return;
	}
	struct stat s;
	const QByteArray path = QFile::encodeName(folder.toLocalFile());
	if (!folder.isLocalFile() || stat(path.constData(), &s) || s.st_uid != 0 || access(path.constData(), W_OK) == 0 || errno != EACCES)
		return;
	const QString disk = m_model->removable(folder);
	if (disk.isEmpty() || PlacesModel::hasSystem(folder.toLocalFile()))
		return;
	pane->notice()->offer(QStringLiteral("You can only read what is on this disk, because it was set up on another computer."), QStringLiteral("Allow changes"), [this, pane, folder, disk] {
		QDBusMessage ask = QDBusMessage::createMethodCall(QStringLiteral("org.freedesktop.UDisks2"), disk, QStringLiteral("org.freedesktop.UDisks2.Filesystem"), QStringLiteral("TakeOwnership"));
		ask << QVariantMap();
		ask.setInteractiveAuthorizationAllowed(true);
		auto *answer = new QDBusPendingCallWatcher(QDBusConnection::systemBus().asyncCall(ask, 300'000), this);	// time for the password
		connect(answer, &QDBusPendingCallWatcher::finished, this, [this, pane, folder](QDBusPendingCallWatcher *answer) {
			answer->deleteLater();
			if (!pane || pane->url() != folder)
				return;
			if (!answer->isError()) {
				m_details->show({}, {}, {});	// it would keep what was true before
				pane->reload();
			} else if (!answer->error().name().contains(QLatin1String("NotAuthorized"))) {
				pane->notice()->say(QStringLiteral("This disk still can't be changed: %1").arg(answer->error().message()));
			}
		});
	});
}

/** Valcon's firewall drops the answers with which computers of Windows show themselves, so there has to be a way by hand. */
void Window::connectFolder()
{
	auto *dialog = new QDialog(this);
	dialog->setAttribute(Qt::WA_DeleteOnClose);
	dialog->setWindowTitle(QStringLiteral("Connect to a network folder"));
	auto *address = new QLineEdit;
	address->setPlaceholderText(QStringLiteral("\\\\computer\\folder"));
	address->setAccessibleName(QStringLiteral("Address of the folder"));
	auto *hint = Look::label(QStringLiteral("Type the name of the computer and of the folder it shares. If the name isn't found, use the computer's number instead, "
											"such as 192.168.1.20/Photos. Windows shows it in its settings under Network, as the IPv4 address."), Look::Normal, true);
	hint->setWordWrap(true);
	auto *computers = new QListWidget;
	computers->setAccessibleName(QStringLiteral("Computers that share folders"));
	computers->setMinimumHeight(130);
	computers->hide();
	auto *result = Look::label(QString(), Look::Normal, true);
	result->setWordWrap(true);
	result->hide();
	auto *keep = new QCheckBox(QStringLiteral("Keep it in the list on the left"));
	keep->setChecked(true);
	auto *buttons = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
	QPushButton *ok = buttons->button(QDialogButtonBox::Ok);
	ok->setText(QStringLiteral("Connect"));
	ok->setEnabled(false);
	connect(address, &QLineEdit::textChanged, ok, [ok](const QString &text) {
		ok->setEnabled(!Network::address(text).isEmpty());
	});
	QPushButton *look = buttons->addButton(QStringLiteral("Look for computers"), QDialogButtonBox::ActionRole);
	look->setAutoDefault(false);
	look->setToolTip(QStringLiteral("Asks every address of your network whether it shares folders"));
	if (QFile::exists(QStringLiteral("/run/valcon-security/firewall"))) {	// it would show this computer to a whole network
		look->setEnabled(false);
		look->setToolTip(QStringLiteral("Not while security mode is on"));
	}
	connect(look, &QPushButton::clicked, dialog, [dialog, hint, computers, result, look] {
		look->setEnabled(false);
		hint->hide();
		computers->clear();
		computers->show();
		result->setText(QStringLiteral("Looking for computers …"));
		result->show();
		dialog->adjustSize();
		auto *nearby = new Nearby(dialog);
		const auto entry = [computers](const QString &address) {
			for (int row = 0; row < computers->count(); ++row) {
				if (computers->item(row)->data(Qt::UserRole) == address)
					return computers->item(row);
			}
			return static_cast<QListWidgetItem *>(nullptr);
		};
		connect(nearby, &Nearby::found, computers, [computers](const QString &address) {
			auto *item = new QListWidgetItem(QIcon::fromTheme(QStringLiteral("computer")), address, computers);
			item->setData(Qt::UserRole, address);
		});
		connect(nearby, &Nearby::named, computers, [entry](const QString &address, const QString &name) {
			if (QListWidgetItem *item = entry(address))	// anyone can send a name
				item->setText(QStringLiteral("%1 (%2)").arg(name, address));
		});
		connect(nearby, &Nearby::finished, dialog, [dialog, nearby, computers, result, look] {
			nearby->deleteLater();
			look->setEnabled(true);
			computers->setVisible(computers->count());
			result->setText(computers->count() ? QStringLiteral("Choose a computer to see its folders.")
											   : QStringLiteral("No computer here shares folders. In Windows, turn on “File and printer sharing” and set the network to “Private”."));
			dialog->adjustSize();
		});
		nearby->look(Nearby::addresses());
	});
	connect(computers, &QListWidget::currentItemChanged, address, [address](QListWidgetItem *item) {
		if (item)
			address->setText(item->data(Qt::UserRole).toString());
	});
	connect(computers, &QListWidget::itemDoubleClicked, dialog, &QDialog::accept);
	connect(buttons, &QDialogButtonBox::accepted, dialog, &QDialog::accept);
	connect(buttons, &QDialogButtonBox::rejected, dialog, &QDialog::reject);
	connect(dialog, &QDialog::accepted, this, [this, address, keep] {
		const QUrl url = Network::address(address->text()).adjusted(QUrl::StripTrailingSlash);
		m_keep = keep->isChecked() ? url : QUrl();
		go(url);
	});
	auto *layout = new QVBoxLayout(dialog);
	layout->addWidget(address);
	layout->addWidget(hint);
	layout->addWidget(result);
	layout->addWidget(computers);
	layout->addWidget(keep);
	layout->addWidget(buttons);
	dialog->setMinimumWidth(460);
	dialog->open();
}

// Tabs

Tab *Window::openTab(const QUrl &url, bool show)
{
	auto *t = new Tab(m_model);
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
	const QUrl url = pane()->isStart() ? QUrl::fromLocalFile(QDir::homePath()) : pane()->folder();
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
		m_address->setLocationUrl(p->isStart() ? QUrl::fromLocalFile(QDir::homePath()) : p->folder());
	}
	m_where->setCurrentIndex(p->isStart());
	m_fields->setCurrentWidget(p->field());
	m_places->setUrl(p->folder());
	setWindowTitle(p->title());
	if (m_atStart != p->isStart()) {
		m_atStart = p->isStart();
		arrange();
	}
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
	if (m_quick && m_quick->isVisible()) {
		const KFileItem current = items.contains(p->view()->current()) || items.isEmpty() ? p->view()->current() : items.first();
		if (current.isNull())
			m_quick->hide();
		else
			m_quick->look(current);
	}

	const auto enable = [this](const char *name, bool on) {
		action(QString::fromLatin1(name))->setEnabled(on);
	};
	const auto check = [this](const char *name, bool on) {
		action(QString::fromLatin1(name))->setChecked(on);
	};
	const KFileItemListProperties can(items);
	const bool any = !items.isEmpty(), trash = p->isTrash();
	const bool start = p->isStart();
	const bool write = !start && !trash && KFileItemListProperties(KFileItemList({folderItem()})).supportsWriting();
	enable("back", p->canGoBack());
	enable("forward", p->canGoForward());
	enable("up", p->canGoUp());
	enable("reopen-tab", !m_closed.isEmpty());
	enable("cut", any && can.supportsMoving());
	enable("copy", any);
	enable("quick", any);
	enable("rename", any && !trash && can.supportsMoving());
	enable("trash", any && (hasTrash(p, can) ? can.supportsMoving() : can.supportsDeleting()));
	enable("delete", any && can.supportsDeleting());
	enable("restore", any && trash);
	enable("new-folder", write);
	m_new->setEnabled(write);
	for (QToolButton *b : std::as_const(m_named)) {
		if (b->objectName() == QLatin1String("new"))
			b->setEnabled(write);
		else if (b->property("folder").toBool())
			b->setEnabled(!start);
	}
	for (const char *name : {"tiles", "table", "larger", "smaller", "usual-size", "hidden", "all", "invert", "properties", "details"})
		enable(name, !start);
	m_zoom->setEnabled(!start);
	{
		const QSignalBlocker quiet(m_zoom);
		m_zoom->setRange(0, p->view()->largestZoom());
		m_zoom->setValue(p->view()->zoom());
	}
	m_fields->setVisible(width() >= MIDDLE || p->isFinding());
	check("start", start);
	enable("copy-other", any && tab()->other() && !tab()->other()->isStart());
	enable("move-other", any && tab()->other() && !tab()->other()->isStart() && can.supportsMoving());
	bool paste = false;
	const QString pasteText = KIO::pasteActionText(QApplication::clipboard()->mimeData(), &paste, folderItem());
	paste = paste && !trash && !start;
	enable("paste", paste);
	action(QStringLiteral("paste"))->setText(paste ? pasteText : QStringLiteral("Paste"));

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
	if (pane()->isStart())	// it says that itself
		return;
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
	if (event->type() == QEvent::ApplicationFontChange || event->type() == QEvent::StyleChange) {
		m_room = 0;
		QMetaObject::invokeMethod(this, &Window::arrangeBars, Qt::QueuedConnection);
	}
	return QMainWindow::event(event);
}

/** In a narrow window, the files need the room themselves. */
void Window::arrange()
{
	m_across->widget(0)->setVisible(m_wantsPlaces && width() >= MIDDLE);
	m_details->setVisible(m_wantsDetails && width() >= WIDE && !m_atStart);
}

/** The buttons have words where there is room for them. */
void Window::arrangeBars()
{
	const auto words = [this](bool show) {
		for (QToolButton *b : std::as_const(m_named))
			b->setToolButtonStyle(show ? Qt::ToolButtonTextBesideIcon : Qt::ToolButtonIconOnly);
	};
	for (QToolButton *b : std::as_const(m_spare))
		b->setVisible(width() >= MIDDLE);
	if (!m_room) {
		words(true);
		m_room = m_commands->sizeHint().width();
	}
	words(width() >= m_room);
	m_fields->setVisible(width() >= MIDDLE || (m_tabs->count() && pane()->isFinding()));
}

void Window::resizeEvent(QResizeEvent *event)
{
	QMainWindow::resizeEvent(event);
	arrangeBars();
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
	if (across[2] && !m_details->isHidden())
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
	if (url.isEmpty())	// a disk that did not open
		return;
	if (Start::is(url)) {
		pane()->go(Start::url());
		return;
	}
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

/** Show what is in the chosen file, without another program. */
void Window::quick()
{
	const KFileItemList items = pane()->view()->chosen();
	if (items.isEmpty())
		return;
	if (!m_quick) {
		m_quick = new Quick(this);
		connect(m_quick, &Quick::opened, this, [this](const KFileItem &item) {
			open({item});
		});
		connect(m_quick, &Quick::moved, this, [this](QKeyEvent *event) {
			if (event->key() == Qt::Key_Left || event->key() == Qt::Key_Right) {
				pane()->view()->step((event->key() == Qt::Key_Right) == isLeftToRight() ? 1 : -1);
				return;
			}
			QKeyEvent same(event->type(), event->key(), event->modifiers(), event->text(), event->isAutoRepeat());
			QCoreApplication::sendEvent(pane()->view()->view(), &same);
		});
	}
	const KFileItem current = pane()->view()->current();
	m_quick->look(items.contains(current) ? current : items.first());
	m_quick->activateWindow();
}

void Window::open(const KFileItemList &items)
{
	if (items.isEmpty())
		return;
	Notice *notice = pane()->notice();
	if (items.size() > MANY) {
		notice->offer(QStringLiteral("That opens %1 files at once.").arg(items.size()), QStringLiteral("Open them"), [this, items] {
			openAll(items);
		});
		return;
	}
	openAll(items);
}

void Window::openAll(const KFileItemList &items)
{
	Notice *notice = pane()->notice();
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
	const KService::Ptr with = KApplicationTrader::preferredService(type);	// for .exe not if it is Wine, which runs the program
	if (!with)
		return false;
	if (with->desktopEntryName() == QLatin1String("valcon-open"))	// a program downloaded for Linux, which may not be marked as one
		return true;
	return with->desktopEntryName() == QLatin1String("valcon-store") && QMimeDatabase().mimeTypeForName(type).inherits(QStringLiteral("application/x-ms-dos-executable"));
}

// A program that was taken over can write into these folders of a client's workspace, so nothing in them may be run outside
static bool ofClient(const QString &path)
{
	const QDir clients(QDir::homePath() + QStringLiteral("/engagements"));
	const QString real = QFileInfo(path).canonicalFilePath();
	for (const QString &name : clients.entryList(QDir::Dirs | QDir::NoDotAndDotDot | QDir::Hidden)) {
		if (!QFileInfo::exists(clients.filePath(name + QStringLiteral("/scope.toml"))))
			continue;
		for (const char *part : {"home", "work", "inbox", "tool-home"}) {
			const QString folder = clients.filePath(name + QLatin1Char('/') + QLatin1String(part));
			const QString place = QFileInfo(folder).canonicalFilePath();
			if (path.startsWith(folder + QLatin1Char('/')) || (!place.isEmpty() && real.startsWith(place + QLatin1Char('/'))))
				return true;
		}
	}
	return false;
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
		// KIO asks whether to execute a program. The store first looks for the same app and shows the ways to run the file
		if (forTheStore(item.mimetype())) {
			m_with->runPreferredApplications(files);
			return;
		}
		auto *job = new KIO::OpenUrlJob(item.targetUrl(), item.mimetype());
		job->setUiDelegate(KIO::createDefaultJobUiDelegate(KJobUiDelegate::AutoHandlingEnabled, this));
		job->setShowOpenOrExecuteDialog(!ofClient(item.localPath()));	// without the question it is never run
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
	if (!can.isDirectory())
		menu->addAction(act("quick"));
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

/** KIO tells the list of a search nothing about files that are gone. Delete there again, and it would be an error. */
static void forgetGone()
{
	for (const Window *w : Window::all()) {
		for (FolderModel *m : w->findChildren<FolderModel *>())
			m->forgetGone();
	}
}

void Window::latest(KJob *job)
{
	const auto offer = [] {
		for (const Window *w : std::as_const(s_windows))
			w->action(QStringLiteral("undo"))->setEnabled(s_latest || KIO::FileUndoManager::self()->isUndoAvailable());
	};
	s_latest = job;
	offer();
	connect(job, &KJob::finished, qApp, [job, offer] {
		forgetGone();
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

/** The history does not keep so many files. So without a window, this program goes on until something else is copied. */
static void stay()
{
	static QEventLoopLocker *s_stay = nullptr;
	static const auto s_until = QObject::connect(QApplication::clipboard(), &QClipboard::dataChanged, qApp, [] {
		const QClipboard *board = QApplication::clipboard();
		if (!board->ownsClipboard() || !board->mimeData()->hasFormat(HINT))
			delete std::exchange(s_stay, nullptr);
	});
	if (!s_stay)
		s_stay = new QEventLoopLocker;
}

void Window::copy(bool cut)
{
	const KFileItemList items = pane()->view()->chosen();
	if (items.isEmpty())
		return;
	QMimeData *data = FolderModel::mimeData(items);
	KIO::setClipboardDataCut(data, cut);
	const bool many = items.size() > MANY_COPIED;
	if (many)	// Plasma's clipboard history draws each of them, and stood still for minutes with 20,000. It skips what has this
		data->setData(HINT, QByteArrayLiteral("secret"));
	QApplication::clipboard()->setMimeData(data);
	if (many)
		stay();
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

/** KIO stops before a file that is too large, but does not say what helps. */
static void tell(KJob *done)
{
	if (done->error() == KIO::ERR_FILE_TOO_LARGE_FOR_FAT32) {
		const QString text = QStringLiteral("“%1” is larger than 4 GB, and this disk can't hold files of that size. The copy stopped there.\n\n"
			"To use the disk for large files, move everything on it to another place. Then format it as exFAT in the Partition Manager. "
			"Windows and Macs can read that too.").arg(Look::plain(done->errorText().section(QLatin1Char('/'), -1), 60));	// a path, where # and ? are part of the name
		QMessageBox::warning(KJobWidgets::window(done), QStringLiteral("File too large for this disk"), text.toHtmlEscaped().replace(QLatin1Char('\n'), QStringLiteral("<br>")));
	} else if (done->error() && done->error() != KIO::ERR_NO_CONTENT) {	// that is a "Cancel" at the name, and has no text
		done->uiDelegate()->showErrorMessage();
	}
}

void Window::paste(const QUrl &folder)
{
	const QMimeData *data = QApplication::clipboard()->mimeData();
	const QList<QUrl> from = data ? data->urls() : QList<QUrl>();	// none while it is empty
	const bool beside = areIn(from, folder), cut = !from.isEmpty() && KIO::isClipboardDataCut(data);
	if (cut && (beside || (s_moving && s_moved == from)))
		return;	// they are there already, or on their way
	QMimeData *sorted = pictureFirst(data);
	KIO::PasteJob *job = KIO::paste(sorted ? sorted : data, folder);
	if (sorted)
		sorted->setParent(job);
	if (cut) {
		s_moving = job;
		s_moved = from;
	}
	connect(job, &KIO::PasteJob::copyJobStarted, this, beside ? &nameQuietly : &Unfinished::watch);
	latest(job);
	KJobWidgets::setWindow(job, this);
	connect(job, &KJob::result, this, &tell);
	QPointer<Pane> p = pane();
	p->expect();
	connect(job, &KIO::PasteJob::itemCreated, this, [p, folder](const QUrl &url) {
		if (p && KIO::upUrl(url).matches(folder, QUrl::StripTrailingSlash))	// not what is inside the folders that come
			p->made(url);
	});
}

void Window::drop(QDropEvent *event, const QUrl &folder)
{
	const bool beside = areIn(KUrlMimeData::urlsFromMimeData(event->mimeData()), folder);
	KIO::DropJob *job = KIO::drop(event, folder);
	connect(job, &KIO::DropJob::copyJobStarted, this, beside ? &nameQuietly : &Unfinished::watch);
	latest(job);
	KJobWidgets::setWindow(job, this);
	connect(job, &KJob::result, this, &tell);
	QPointer<Pane> p = pane();
	p->expect();
	connect(job, &KIO::DropJob::itemCreated, this, [p, folder](const QUrl &url) {
		if (p && KIO::upUrl(url).matches(folder, QUrl::StripTrailingSlash))	// not what is inside the folders that come
			p->made(url);
	});
}

/** The job belongs to the window, which stays in the background until it is done. See closeEvent(). */
KJob *Window::erase(const QList<QUrl> &urls, Ask::DeletionType how)
{
	auto *job = new KIO::DeleteOrTrashJob(urls, how, Ask::DefaultConfirmation, this);
	if (how == Ask::Trash)
		latest(job);
	++m_erasing;
	const QSet<QUrl> these(urls.begin(), urls.end());
	m_leaving += these;
	connect(job, &KJob::finished, this, [this, these] {
		m_leaving -= these;
		forgetGone();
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
	QList<QUrl> urls = items.urlList();
	urls.removeIf([this](const QUrl &url) {	// a key pressed twice, before the first time is done
		return m_leaving.contains(url);
	});
	if (urls.isEmpty())
		return;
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

/** KIO stops at the first file whose place is taken, and would leave all others in the trash. So go on after that one. */
static void putBack(QPointer<Pane> pane, KFileItemList items, int all, QStringList failed)
{
	KIO::RestoreJob *job = KIO::restoreFromTrash(items.urlList());
	if (pane)
		KJobWidgets::setWindow(job, pane->window());
	QObject::connect(job, &KJob::result, qApp, [pane, items, all, failed](KJob *job) mutable {
		if (job->error() == KIO::ERR_USER_CANCELED)
			return;
		if (job->error()) {
			failed += job->errorString();
			QList<QUrl> back;
			while (items.size() > 1 && !items.first().localPath().isEmpty() && !QFileInfo(items.first().localPath()).isSymLink() && !QFileInfo::exists(items.first().localPath()))
				back += items.takeFirst().url();
			if (!back.isEmpty())	// KIO only says so when all went well
				org::kde::KDirNotify::emitFilesRemoved(back);
			items.removeFirst();
		}
		if (job->error() && !items.isEmpty())
			putBack(pane, items, all, failed);
		else if (pane && !failed.isEmpty())
			pane->notice()->say(failed.size() == 1 ? failed.first() : QStringLiteral("%1 of %2 were not put back. The first one: %3").arg(QString::number(failed.size()), QString::number(all), failed.first()));
	});
}

void Window::restore()
{
	const KFileItemList items = pane()->view()->chosen();
	if (!items.isEmpty())
		putBack(pane(), items, int(items.size()), {});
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
	if (other->isStart())
		return;
	const QUrl folder = other->folder();
	const bool beside = areIn(urls, folder);
	if (beside && move)
		return;	// they are there already
	KIO::CopyJob *job = move ? KIO::move(urls, folder) : KIO::copy(urls, folder);
	KJobWidgets::setWindow(job, this);
	job->uiDelegate()->setAutoErrorHandlingEnabled(true);
	if (beside)
		nameQuietly(job);
	else
		Unfinished::watch(job);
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
