#include "window.h"

#include "disk.h"
#include "finder.h"
#include "hidden.h"
#include "look.h"
#include "rights.h"
#include "search.h"
#include "settings.h"
#include "shelf.h"
#include "side.h"
#include "terminal.h"
#include "tree.h"

#include <KActionCollection>
#include <KIO/DeleteOrTrashJob>
#include <KIO/OpenFileManagerWindowJob>
#include <KIO/SimpleJob>
#include <KJobWidgets>
#include <KRecentDocument>
#include <KShell>
#include <KTextEditor/Document>
#include <KTextEditor/Editor>
#include <KTextEditor/View>
#include <KWindowSystem>
#include <QAbstractButton>
#include <QAction>
#include <QApplication>
#include <QBoxLayout>
#include <QClipboard>
#include <QCloseEvent>
#include <QDialog>
#include <QDir>
#include <QFileDialog>
#include <QFileInfo>
#include <QInputDialog>
#include <QLineEdit>
#include <QMenu>
#include <QMessageBox>
#include <QMimeData>
#include <QPainter>
#include <QRegularExpression>
#include <QSplitter>
#include <QStackedWidget>
#include <QStyleOptionFrame>
#include <QTabBar>
#include <QToolButton>
#include <QWindow>

using namespace std::chrono_literals;
using KTextEditor::Cursor, KTextEditor::Document, KTextEditor::View;

static const int NARROW = 620;	// below this width, the text needs the room itself
static const qint64 LARGE = 200'000'000;
static const int RECENT = 40, CLOSED = 20;
static const char AT[] = "at";	// where to go in a text that nobody has looked at yet
static const char NAME[] = "name";	// for a text that is no file, and never becomes one
static const char MIXED[] = "mixed";	// for one that saving changes, if someone wants it all the same

static QList<Window *> s_windows;

static QString s(const char *text)
{
	return QString::fromUtf8(text);
}

/** Where a text is, as people write it. */
static QString place(const QUrl &url)
{
	return url.isLocalFile() ? KShell::tildeCollapse(url.toLocalFile()) : url.toDisplayString();
}

static bool isInside(const QUrl &url, const QString &path)
{
	const QString file = url.toLocalFile();
	return file == path || file.startsWith(path + QLatin1Char('/'));
}

/** An address for a file on the disk. A password in it stays out. */
static QString written(const QUrl &url)
{
	return url.toString(QUrl::RemovePassword);
}

/** Where someone who opens a file most likely looks for it. */
static QUrl start(const Window *window)
{
	const QUrl url = window->document() ? window->document()->url() : QUrl();
	if (!url.isEmpty())
		return url.adjusted(QUrl::RemoveFilename);
	return QUrl::fromLocalFile(window->folder().isEmpty() ? QDir::homePath() : window->folder());
}

// What was used and opened since the last time that it was written down. Opening doesn't wait for the disk
static QStringList s_used;
static QList<QUrl> s_opened;

/** The files and folders that were used last. */
static QStringList recent()
{
	QStringList all = s_used + Settings().value(s("recent")).toStringList();
	all.removeDuplicates();
	return all.mid(0, RECENT);
}

static void remember(const QUrl &url)
{
	const QString text = written(url);
	s_used.removeAll(text);
	s_used.prepend(text);
}

static void writeRecent()
{
	if (!s_used.isEmpty())
		Settings().setValue(s("recent"), recent());
	s_used.clear();
	for (const QUrl &url : std::exchange(s_opened, {}))
		KRecentDocument::add(url.adjusted(QUrl::RemovePassword), s("valcon-editor"));	// for the launcher and for other programs
}

QList<Target> Target::of(const QList<QUrl> &urls)
{
	QList<Target> all;
	for (const QUrl &url : urls)
		all += {url};
	return all;
}

Target Target::from(const QString &text, const QString &here)
{
	static const QRegularExpression place(s("^(.+?):(\\d+)(?::(\\d+))?:?$"));
	if (const QRegularExpressionMatch m = place.match(text); m.hasMatch() && !QFileInfo::exists(QDir(here).filePath(text))) {
		const QString file = QDir(here).filePath(m.captured(1));
		if (QFileInfo::exists(file))
			return {QUrl::fromLocalFile(QDir::cleanPath(file)), {std::max(0, m.captured(2).toInt() - 1), std::max(0, m.captured(3).toInt() - 1)}};
	}
	// A name may have colons too. In an address, a slash comes after the first one.
	static const QRegularExpression address(s("^[A-Za-z][A-Za-z0-9+.-]*:/"));
	if (address.match(text).hasMatch() && !QFileInfo::exists(QDir(here).filePath(text)))
		return {QUrl(text)};
	return {QUrl::fromLocalFile(QDir::cleanPath(QDir(here).filePath(text)))};
}

/** Says where the text is. A click opens the field to find another one. */
class Field : public QAbstractButton
{
public:
	Field()
	{
		setSizePolicy(QSizePolicy::Expanding, QSizePolicy::Fixed);
		setFocusPolicy(Qt::TabFocus);
		setToolTip(s("Go to a file (Ctrl+P)"));
		setAccessibleName(s("Go to a file"));
	}
	QSize sizeHint() const override
	{
		static const int height = QLineEdit().sizeHint().height();
		return {260, height};
	}

protected:
	void paintEvent(QPaintEvent *) override
	{
		QPainter p(this);
		QStyleOptionFrame o;
		o.initFrom(this);
		o.lineWidth = style()->pixelMetric(QStyle::PM_DefaultFrameWidth, &o, this);
		o.state |= QStyle::State_Sunken;
		style()->drawPrimitive(QStyle::PE_PanelLineEdit, &o, &p, this);
		const QRect inside = rect().adjusted(8, 0, -8, 0);
		const QIcon icon = QIcon::fromTheme(s("edit-find"));
		icon.paint(&p, QRect(inside.left(), (height() - 16) / 2, 16, 16));
		p.setPen(palette().color(text().isEmpty() ? QPalette::PlaceholderText : QPalette::Text));
		const QRect rest = inside.adjusted(24, 0, 0, 0);
		p.drawText(rest, Qt::AlignVCenter | Qt::AlignLeft | Qt::TextSingleLine, fontMetrics().elidedText(text().isEmpty() ? s("Go to a file") : text(), Qt::ElideMiddle, rest.width()));
	}
};

/** The list on the left stands on a ground of its own. */
class Ground : public QWidget
{
protected:
	void paintEvent(QPaintEvent *) override
	{
		QPainter(this).fillRect(rect(), Look::tint(.04));
	}
};

Window::Window()
	: m_menu(new QMenu(this))
{
	setAttribute(Qt::WA_DeleteOnClose);
	setContextMenuPolicy(Qt::NoContextMenu);
	setMinimumSize(420, 320);
	setAcceptDrops(true);
	m_later.setSingleShot(true);
	connect(&m_later, &QTimer::timeout, this, &Window::titles);
	m_keep.setSingleShot(true);
	m_keep.setInterval(3s);
	connect(&m_keep, &QTimer::timeout, this, &Window::keep);
	buildParts();
	buildActions();
	buildBar();
	Settings settings;
	resize(settings.value(s("size"), QSize(1120, 720)).toSize());
	const int side = settings.value(s("sidebarWidth"), 230).toInt();
	m_across->setSizes({side, width() - side});
	arrange();
	s_windows.prepend(this);
}

Window::~Window()
{
	s_windows.removeOne(this);
	delete m_terminal;
	// The texts go while the window can still hear it
	for (Side *side : sides())
		disconnect(side, nullptr, this, nullptr);
	qDeleteAll(std::exchange(m_documents, {}));
}

QList<Window *> Window::all()
{
	return s_windows;
}

QList<Side *> Window::sides() const
{
	QList<Side *> all;
	for (int i = 0; i < m_sides->count(); ++i)
		all += static_cast<Side *>(m_sides->widget(i));
	return all;
}

Side *Window::side() const
{
	return m_side;
}

Document *Window::document() const
{
	return m_side->document();
}

View *Window::view() const
{
	return m_side->view();
}

QList<Document *> Window::documents() const
{
	return m_documents;
}

QString Window::folder() const
{
	return m_tree->folder();
}

QAction *Window::action(const QString &name) const
{
	return m_actions.value(name);
}

Finder *Window::finder() const
{
	return m_finder;
}

Search *Window::search() const
{
	return m_search;
}

Tree *Window::tree() const
{
	return m_tree;
}

Terminal *Window::terminal() const
{
	return m_terminal;
}

QMenu *Window::menu() const
{
	return m_menu;
}

// The parts of the window

void Window::buildParts()
{
	m_sides = new QSplitter;
	m_sides->setHandleWidth(1);
	m_sides->setChildrenCollapsible(false);
	m_side = addSide();
	m_down = new QSplitter(Qt::Vertical);
	m_down->setHandleWidth(1);
	m_down->setChildrenCollapsible(false);
	m_down->addWidget(m_sides);
	m_down->setStretchFactor(0, 1);

	m_tree = new Tree;
	connect(m_tree, &Tree::chosen, this, [this](const QString &path) {
		open({QUrl::fromLocalFile(path)});
	});
	connect(m_tree, &Tree::folderAsked, this, &Window::askFolder);
	connect(m_tree, &Tree::newFileAsked, this, &Window::newFile);
	connect(m_tree, &Tree::newFolderAsked, this, &Window::newFolder);
	connect(m_tree, &Tree::renameAsked, this, &Window::rename);
	connect(m_tree, &Tree::trashAsked, this, &Window::trash);
	m_search = new Search;
	connect(m_search, &Search::chosen, this, [this](const QString &path, KTextEditor::Range range) {
		if (Window *w = open({QUrl::fromLocalFile(path), range.start()}); w && w->view())
			w->view()->setSelection(range);
	});
	m_page = new QStackedWidget;
	m_page->addWidget(m_tree);
	m_page->addWidget(m_search);
	auto *head = Look::row(2);
	for (const char *name : {"Files", "Search"}) {
		auto *b = new QToolButton;
		b->setText(s(name));
		b->setCheckable(true);
		b->setAutoExclusive(true);
		b->setAutoRaise(true);
		b->setFocusPolicy(Qt::TabFocus);
		const int page = int(m_pages.size());
		connect(b, &QToolButton::clicked, this, [this, page] {
			showSidebar(page);
			if (page)
				m_search->start();
		});
		m_pages += b;
		head->addWidget(b);
	}
	head->addStretch(1);
	auto *column = Look::column(6);
	column->setContentsMargins(6, 6, 6, 6);
	column->addLayout(head);
	column->addWidget(m_page, 1);
	m_sidebar = new Ground;
	m_sidebar->setLayout(column);
	m_pages[0]->setChecked(true);

	m_across = new QSplitter;
	m_across->setHandleWidth(1);
	m_across->setChildrenCollapsible(false);
	m_across->addWidget(m_sidebar);
	m_across->addWidget(m_down);
	m_across->setStretchFactor(1, 1);
}

QAction *Window::add(const char *name, const char *text, const char *icon, const QList<QKeySequence> &keys, std::function<void()> then)
{
	auto *a = new QAction(*icon ? QIcon::fromTheme(s(icon)) : QIcon(), s(text), this);
	a->setObjectName(s(name));
	a->setShortcuts(keys);
	connect(a, &QAction::triggered, this, [then = std::move(then)] {
		then();
	});
	addAction(a);
	m_actions.insert(s(name), a);
	return a;
}

/** Do what the view offers under this name. */
void Window::use(const char *name)
{
	if (View *v = view()) {
		v->setFocus();
		if (QAction *a = v->action(s(name)))
			a->trigger();
	}
}

void Window::buildActions()
{
	const auto key = [](const char *text) {
		return QKeySequence(s(text));
	};
	add("new", "New text", "document-new", {key("Ctrl+N")}, [this] {
		newText();
	});
	add("new-window", "New window", "window-new", {key("Ctrl+Shift+N")}, [] {
		auto *w = new Window;
		w->newText();
		w->show();
	});
	add("open", "Open …", "document-open", {key("Ctrl+O")}, [this] {
		askFile();
	});
	add("open-folder", "Open a folder …", "folder-open", {key("Ctrl+Alt+O")}, [this] {
		askFolder();
	});
	add("close-folder", "Close the folder", "", {}, [this] {
		setFolder({});
	});
	add("find-file", "Go to a file", "", {key("Ctrl+P")}, [this] {
		QStringList files;
		for (const QString &text : recent()) {
			const QUrl url(text);
			if (url.isLocalFile() && QFileInfo(url.toLocalFile()).isFile() && url != document()->url())
				files += url.toLocalFile();
		}
		m_finder->start(folder(), files);
	});
	add("save", "Save", "document-save", {key("Ctrl+S")}, [this] {
		save(document());
	});
	add("save-as", "Save as …", "document-save-as", {key("Ctrl+Shift+S")}, [this] {
		saveAs(document());
	});
	add("save-all", "Save all", "document-save-all", {}, [this] {
		for (const QPointer<Document> &d : QList<QPointer<Document>>(m_documents.begin(), m_documents.end())) {	// one can go while another waits for a password
			if (d && d->isModified() && !save(d))
				return;
		}
	});
	add("close", "Close", "tab-close", {key("Ctrl+W")}, [this] {
		if (m_documents.size() == 1 && blank())
			close();
		else
			close(document(), side());
	});
	add("reopen", "Open the closed file again", "", {key("Ctrl+Shift+T")}, [this] {
		if (!m_closed.isEmpty())
			open(m_closed.takeLast());
	});
	add("next", "Next text", "", {key("Ctrl+Tab"), key("Ctrl+PgDown")}, [this] {
		side()->step(1);
		focusText();
	});
	add("previous", "Previous text", "", {key("Ctrl+Shift+Tab"), key("Ctrl+PgUp")}, [this] {
		side()->step(-1);
		focusText();
	});
	add("find", "Find", "edit-find", {key("Ctrl+F")}, [this] {
		use("edit_find");
	});
	add("replace", "Replace", "edit-find-replace", {key("Ctrl+H"), key("Ctrl+R")}, [this] {
		use("edit_replace");
	});
	add("line", "Go to a line", "go-jump", {key("Ctrl+G")}, [this] {
		use("go_goto_line");
	});
	add("search", "Search in all files", "edit-find", {key("Ctrl+Shift+F")}, [this] {
		QString text = view() ? view()->selectionText() : QString();
		if (text.contains(QLatin1Char('\n')))
			text.clear();
		showSidebar(1);
		m_search->start(text);
	});
	add("split", "Two texts side by side", "view-split-left-right", {key("Ctrl+\\")}, [this] {
		split();
	})->setCheckable(true);
	add("other", "Go to the other side", "", {key("F6")}, [this] {
		for (Side *other : sides()) {
			if (other != side()) {
				setActive(other);
				focusText();
				return;
			}
		}
	});
	add("terminal", "Terminal", "utilities-terminal-symbolic", {key("F4")}, [this] {
		showTerminal(!m_terminal || m_terminal->isHidden());
	})->setCheckable(true);
	add("sidebar", "Files of the folder", "sidebar-expand-left", {key("F9")}, [this] {
		if (m_sidebar->isHidden()) {
			showSidebar(m_page->currentIndex());
		} else {
			m_wantsSidebar = false;
			arrange();
			focusText();
		}
	})->setCheckable(true);
	add("settings", "Settings for texts …", "configure", {}, [this] {
		KTextEditor::Editor::instance()->configDialog(this);
	});
	add("quit", "Close all windows", "application-exit", {key("Ctrl+Q")}, [] {
		for (const QPointer<Window> &w : QList<QPointer<Window>>(s_windows.begin(), s_windows.end())) {	// one can go while another waits for a password
			if (w && !w->close())
				return;
		}
	});
}

void Window::buildBar()
{
	auto *bar = Look::row(2);
	bar->setContentsMargins(6, 6, 6, 6);
	const auto button = [&](const char *name) {
		QAction *a = action(s(name));
		auto *b = new QToolButton;
		b->setDefaultAction(a);
		b->setAutoRaise(true);
		b->setIconSize({22, 22});
		const QString keys = a->shortcut().toString(QKeySequence::NativeText);
		b->setToolTip(keys.isEmpty() ? a->text() : s("%1 (%2)").arg(a->text(), keys));
		bar->addWidget(b);
	};
	for (const char *name : {"sidebar", "new", "open", "save"})
		button(name);
	m_field = new Field;
	connect(m_field, &QAbstractButton::clicked, action(s("find-file")), &QAction::trigger);
	bar->addSpacing(4);
	bar->addWidget(m_field, 1);
	bar->addSpacing(4);
	for (const char *name : {"find", "split", "terminal"})
		button(name);
	auto *more = new QToolButton;
	more->setIcon(QIcon::fromTheme(s("application-menu")));
	more->setIconSize({22, 22});
	more->setAutoRaise(true);
	more->setToolTip(s("Menu (F10)"));
	more->setAccessibleName(s("Menu"));
	more->setMenu(m_menu);
	more->setPopupMode(QToolButton::InstantPopup);
	bar->addWidget(more);
	add("menu", "Menu", "", {QKeySequence(Qt::Key_F10)}, [more] {
		more->showMenu();
	});
	connect(m_menu, &QMenu::aboutToShow, this, &Window::fillMenu);

	auto *all = Look::column(0);
	all->addLayout(bar);
	all->addWidget(new Line);
	all->addWidget(m_across, 1);
	auto *middle = new QWidget;
	middle->setLayout(all);
	setCentralWidget(middle);
	m_finder = new Finder(middle);
	connect(m_finder, &Finder::chosen, this, [this](const QString &path, int line) {
		const Cursor at = line > 0 ? Cursor(line - 1, 0) : Cursor::invalid();
		if (path.isEmpty())
			goTo(at);
		else
			open({QUrl::fromLocalFile(path), at});
		focusText();
	});
	connect(m_finder, &Finder::closed, this, &Window::focusText);
}

void Window::fillMenu()
{
	m_menu->clear();
	const auto mine = [this](QMenu *menu, std::initializer_list<const char *> names) {
		for (const char *name : names)
			*name ? menu->addAction(action(s(name))) : (void)menu->addSeparator();
	};
	// What the text can do has names of its own, and no key if the window has another use for it
	const auto its = [this](QMenu *menu, const char *name, const char *text) {
		QAction *a = view() ? view()->action(s(name)) : nullptr;
		if (!a)
			return;
		if (a->menu()) {
			a->setText(s(text));
			menu->addAction(a);
			return;
		}
		auto *copy = menu->addAction(a->icon(), s(text), a, &QAction::trigger);
		copy->setShortcut(a->shortcut());
		copy->setShortcutContext(Qt::WidgetShortcut);	// only to show it
		copy->setEnabled(a->isEnabled());
		if (a->isCheckable()) {
			copy->setCheckable(true);
			copy->setChecked(a->isChecked());
		}
	};
	const auto sub = [this](const char *icon, const char *text) {
		return m_menu->addMenu(QIcon::fromTheme(s(icon)), s(text));
	};

	mine(m_menu, {"new", "new-window", "open", "open-folder"});
	QMenu *last = sub("document-open-recent", "Open again");
	for (const QString &text : recent().mid(0, 20)) {
		const QUrl url(text);
		if (url == document()->url() || (url.isLocalFile() && !QFileInfo::exists(url.toLocalFile())))
			continue;
		last->addAction(Look::plain(place(url), 90).replace(QLatin1Char('&'), s("&&")), this, [this, url] {
			open({url});
		});
	}
	last->setEnabled(!last->isEmpty());
	last->addSeparator();
	last->addAction(s("Forget these"), this, [] {
		s_used.clear();
		Settings().remove(s("recent"));
	});
	mine(m_menu, {"", "save", "save-as", "save-all"});
	its(m_menu, "file_reload", "Read the file again");
	its(m_menu, "file_print", "Print …");
	m_menu->addSeparator();

	QMenu *edit = sub("edit-find-replace", "Edit");
	its(edit, "edit_undo", "Undo");
	its(edit, "edit_redo", "Redo");
	edit->addSeparator();
	mine(edit, {"find", "replace", "search", "find-file", "line"});
	QMenu *text = sub("text-field", "Text");
	its(text, "tools_toggle_comment", "Comment or not");
	its(text, "tools_indent", "Indent");
	its(text, "tools_unindent", "Indent less");
	its(text, "tools_join_lines", "Join the lines");
	text->addSeparator();
	its(text, "tools_uppercase", "Large letters");
	its(text, "tools_lowercase", "Small letters");
	its(text, "remove_trailing_spaces", "Remove spaces at the ends of lines");
	its(text, "tools_toggle_automatic_spell_checking", "Check the spelling");
	text->addSeparator();
	its(text, "tools_scripts", "Sort and more");
	its(text, "tools_highlighting", "Kind of text");
	its(text, "set_encoding", "Encoding");
	its(text, "set_eol", "Ends of lines");
	QMenu *look = sub("view-visible", "View");
	mine(look, {"sidebar", "terminal", "split", "other", ""});
	its(look, "view_dynamic_word_wrap", "Wrap long lines");
	its(look, "view_line_numbers", "Line numbers");
	its(look, "view_scrollbar_minimap", "Small picture of the text");
	its(look, "view_show_whitespaces", "Show spaces and tabs");
	look->addSeparator();
	its(look, "view_inc_font_sizes", "Larger");
	its(look, "view_dec_font_sizes", "Smaller");
	its(look, "view_reset_font_sizes", "Usual size");
	mine(m_menu, {"", "reopen"});
	if (!folder().isEmpty())
		mine(m_menu, {"close-folder"});
	mine(m_menu, {"settings", "", "quit"});
	action(s("reopen"))->setEnabled(!m_closed.isEmpty());
	action(s("other"))->setEnabled(sides().size() > 1);
}

// Sides

Side *Window::addSide()
{
	auto *side = new Side;
	m_sides->addWidget(side);
	m_sides->setStretchFactor(m_sides->count() - 1, 1);
	connect(side, &Side::touched, this, [this, side] {
		setActive(side);
	});
	connect(side, &Side::changed, this, [this, side] {
		if (side == m_side)
			front();
	});
	connect(side, &Side::viewMade, this, &Window::prepare);
	connect(side, &Side::closeAsked, this, [this, side](Document *d) {
		close(d, side);
	});
	connect(side, &Side::menuAsked, this, [this, side](Document *d, const QPoint &where) {
		setActive(side);
		tabMenu(d, where);
	});
	connect(side->bar(), &QTabBar::tabBarClicked, this, &Window::focusText, Qt::QueuedConnection);
	connect(side->bar(), &QTabBar::tabMoved, &m_keep, qOverload<>(&QTimer::start));
	return side;
}

void Window::setActive(Side *side)
{
	if (side == m_side)
		return;
	m_side = side;
	mark();
	front();
}

void Window::mark()
{
	const QList<Side *> all = sides();
	for (Side *side : all)
		side->setMark(all.size() > 1, side == m_side);
	action(s("split"))->setChecked(all.size() > 1);
}

/** Take a side away. Its texts must have gone, or be on the other side. */
void Window::leaveSide(Side *side)
{
	disconnect(side, nullptr, this, nullptr);
	side->hide();
	side->setParent(nullptr);
	side->deleteLater();
	if (m_side == side)
		m_side = sides().first();
	mark();
	front();
}

void Window::split()
{
	for (Side *other : sides()) {
		if (other != m_side) {
			for (Document *d : other->documents())
				m_side->add(d, m_side->bar()->count());
			leaveSide(other);
			titles();
			focusText();
			return;
		}
	}
	Document *d = document();
	const Cursor at = view()->cursorPosition();
	Side *other = addSide();
	other->show(d)->setCursorPosition(at);
	titles();
	setActive(other);
	focusText();
}

void Window::prepare(View *view)
{
	// A key with two meanings would do nothing
	QSet<QKeySequence> taken;
	for (const QAction *a : std::as_const(m_actions)) {
		const QList<QKeySequence> keys = a->shortcuts();
		taken.unite({keys.begin(), keys.end()});
	}
	for (QAction *a : view->actionCollection()->actions()) {
		QList<QKeySequence> keys = a->shortcuts();
		if (keys.removeIf([&](const QKeySequence &k) {
				return taken.contains(k);
			}))
			a->setShortcuts(keys);
	}
	view->setContextMenu(view->defaultContextMenu());
	// KTextEditor has no public header for this signal
	connect(view, SIGNAL(dropEventPass(QDropEvent *)), this, SLOT(dropped(QDropEvent *)));
	if (auto *hidden = view->document()->findChild<Hidden *>())
		hidden->mark(view);
	if (const QVariant at = view->document()->property(AT); at.isValid()) {
		view->document()->setProperty(AT, {});
		view->setCursorPosition(at.value<Cursor>());
	}
}

// Texts

Document *Window::make()
{
	Document *d = KTextEditor::Editor::instance()->createDocument(this);
	m_documents += d;
	new Shelf(d);
	new Disk(d);
	connect(new Hidden(d), &Hidden::plainAsked, this, [this](const Document *from) {
		Document *copy = make();
		copy->setProperty(NAME, s("%1, in its real order").arg(nameOf(from)));
		copy->setText(Hidden::plain(from->text()));
		copy->setHighlightingMode(from->highlightingMode());
		copy->setModified(false);
		copy->setReadWrite(false);
		m_side->show(copy);
		titles();
		focusText();
	});
	d->setModifiedOnDiskWarning(true);
	const auto soon = [this] {
		m_later.start();
	};
	connect(d, &Document::documentNameChanged, this, soon);
	connect(d, &Document::modifiedChanged, this, soon);
	connect(d, &Document::documentUrlChanged, this, [this](Document *it) {
		if (!it->url().isEmpty())
			s_opened += it->url();
		m_later.start();
		m_keep.start();
	});
	return d;
}

Document *Window::newText(const QString &text)
{
	Document *d = text.isEmpty() ? nullptr : blank();
	if (!d)
		m_side->show(d = make());
	if (!text.isEmpty()) {
		d->setText(text);
		view()->setCursorPosition(Cursor::start());
	}
	titles();
	focusText();
	return d;
}

/** A text that nobody wrote in. It makes room for a file. */
Document *Window::blank() const
{
	Document *d = document();
	return d && d->url().isEmpty() && d->isEmpty() && !d->isModified() && d != m_saving ? d : nullptr;
}

Document *Window::find(const QUrl &url) const
{
	const QString path = url.isLocalFile() ? QFileInfo(url.toLocalFile()).canonicalFilePath() : QString();
	for (Document *d : m_documents) {
		if (d->url() == url || (!path.isEmpty() && d->url().isLocalFile() && QFileInfo(d->url().toLocalFile()).canonicalFilePath() == path))
			return d;
	}
	return nullptr;
}

/** The texts in all windows whose files are this one, or are in this folder. */
QList<std::pair<Window *, Document *>> Window::below(const QString &path)
{
	QList<std::pair<Window *, Document *>> all;
	for (Window *w : std::as_const(s_windows)) {
		for (Document *d : std::as_const(w->m_documents)) {
			if (isInside(d->url(), path))
				all += {w, d};
		}
	}
	return all;
}

Window *Window::open(const Target &target, How how)
{
	const QUrl url = target.url.adjusted(QUrl::NormalizePathSegments);
	for (Window *w : std::as_const(s_windows)) {
		if (Document *d = w->find(url)) {
			if (how == Front) {
				Side *there = w->m_side;
				for (Side *side : w->sides()) {
					if (side->holds(d) && !there->holds(d))
						there = side;
				}
				w->setActive(there);
				there->show(d);
				w->goTo(target.at);
				if (w != this)
					w->raiseHere();
				w->focusText();
			}
			return w;
		}
	}
	if (url.isLocalFile()) {
		const QFileInfo info(url.toLocalFile());
		const QString name = Look::plain(info.fileName(), 80);
		QString problem;
		if (info.isDir()) {
			setFolder(QDir(info.filePath()).absolutePath());
			return this;
		}
		if (!info.exists() && !QFileInfo(info.path()).isDir())
			problem = s("There is no folder “%1” for this file.").arg(Look::plain(KShell::tildeCollapse(info.path()), 120));
		else if (info.exists() && !info.isFile())
			problem = s("“%1” is not a file with text.").arg(name);
		else if (info.exists() && !info.isReadable())
			problem = s("You may not read “%1”.").arg(name);
		if (!problem.isEmpty()) {
			if (how != Quietly)
				say(problem);
			return nullptr;
		}
		if (info.size() > LARGE) {
			if (how == Quietly)
				return nullptr;
			QMessageBox box(QMessageBox::Question, s("Open this large file?"), s("“%1” has %2. The editor keeps all of it in the memory, and takes a while to read it.").arg(name, Look::size(info.size())), QMessageBox::Open | QMessageBox::Cancel, this);
			box.setTextFormat(Qt::PlainText);
			box.setDefaultButton(QMessageBox::Cancel);
			if (box.exec() != QMessageBox::Open)
				return nullptr;
		}
	}
	if (how == Behind && !document())
		how = Front;
	Document *old = how == Front ? blank() : nullptr;
	Document *d = make();
	if (target.at.isValid())
		d->setProperty(AT, QVariant::fromValue(target.at));
	if (!d->openUrl(url) && how == Quietly) {
		m_documents.removeOne(d);
		delete d;
		return nullptr;
	}
	if (!url.isLocalFile() && target.at.isValid()) {	// its text comes later
		connect(d, &KParts::ReadOnlyPart::completed, this, [this, d, at = target.at] {
			if (d == document())
				goTo(at);
		}, Qt::SingleShotConnection);
	}
	if (how == Behind) {
		m_side->add(d, m_side->bar()->currentIndex());
	} else if (how == Front) {
		m_side->show(d);
		if (old)
			drop(old);
		titles();
		focusText();
	}
	return this;
}

Window *Window::openSome(QList<Target> targets)
{
	Window *there = nullptr;
	while (!there && !targets.isEmpty())
		there = open(targets.takeLast());
	for (const Target &target : std::as_const(targets))
		open(target, Behind);
	titles();
	return there;
}

bool Window::save(Document *document)
{
	const QUrl url = document->url();
	if (url.isEmpty() || !document->isReadWrite())
		return saveAs(document);
	document->findChild<Disk *>()->look();
	return write(document, url);
}

bool Window::saveAs(Document *document)
{
	const QUrl old = document->url();
	const QPointer<Document> d = document;	// a text without a word can go away meanwhile
	const QUrl url = QFileDialog::getSaveFileUrl(this, s("Save as"), old.isLocalFile() ? old : start(this));
	return d && !url.isEmpty() && write(d, url);
}

/** Save this text at this address, which can be its own, and maybe ask if another program changed the file. */
bool Window::write(Document *document, const QUrl &url)
{
	if (m_saving)
		return false;
	// KTextEditor writes over the old file, and on a full disk that leaves an empty one
	if (url.isLocalFile() && !Disk::room(url.toLocalFile(), Disk::size(document))) {
		say(s("“%1” is not saved, because the disk is full. The file is still as it was. Make some room, then save again.").arg(Look::plain(url.fileName(), 60)));
		return false;
	}
	QString risk;
	if (document->property(MIXED).toBool())
		;
	else if (url.isLocalFile() && QFileInfo::exists(url.toLocalFile()) && document->text().contains(QChar(QChar::Null)))	// all ends of lines become the same, and in a picture such bytes mean something else
		risk = s("“%1” is not only text. If you save it here, it can be damaged, and the program that made it may not read it any more.");
	else if (!document->isReadWrite() && !document->property(NAME).isValid() && !document->isDataRecoveryAvailable())	// KTextEditor cut its long lines, or could not read all letters
		risk = s("“%1” has very long lines or letters that the editor can't show as they are. What you save differs from the file that you opened, and a program may not read it any more.");
	if (!risk.isEmpty()) {
		QMessageBox box(QMessageBox::Warning, s("Save this file?"), risk.arg(Look::plain(document->url().isEmpty() ? url.fileName() : document->url().fileName(), 60)), QMessageBox::Save | QMessageBox::Cancel, this);
		box.setTextFormat(Qt::PlainText);
		box.setDefaultButton(QMessageBox::Cancel);
		if (box.exec() != QMessageBox::Save)
			return false;
		document->setProperty(MIXED, true);
	}
	m_saving = document;	// it must not go away until this is over, and a password can take a while
	const bool own = url == document->url();
	Rights rights;
	bool saved = !url.isLocalFile() || !Rights::needed(url.toLocalFile()) || rights.ask();
	if (saved) {
		// Where the file is gone there is nothing to lose, and nothing to ask about
		document->setModifiedOnDiskWarning(!url.isLocalFile() || QFileInfo::exists(url.toLocalFile()));
		saved = own ? document->documentSave() : document->saveAs(url);
		document->setModifiedOnDiskWarning(true);
		saved = document->waitSaveComplete() && saved && !document->isModified();
	} else {
		say(s("“%1” is not saved. That needs the password of an administrator.").arg(Look::plain(url.fileName(), 60)));
	}
	m_saving = nullptr;
	if (saved)
		for (Side *side : sides())
			side->notice()->hide();	// such as that it was not saved
	return saved;
}

/** Whether one of these is being saved right now, and has to stay until that is over. */
bool Window::busy(const QList<Document *> &documents)
{
	if (!m_saving || !documents.contains(m_saving))
		return false;
	say(s("“%1” is still being saved. Answer the question for the password first.").arg(nameOf(m_saving)));
	return true;
}

bool Window::close(Document *document, Side *side)
{
	for (Side *other : sides()) {
		if (other != side && other->holds(document)) {
			side->remove(document);
			if (side->documents().isEmpty())
				leaveSide(side);
			focusText();
			return true;
		}
	}
	if (!mayClose({document}))
		return false;
	drop(document);
	focusText();
	return true;
}

bool Window::discard(Document *document)
{
	if (busy({document}))
		return false;
	drop(document);
	focusText();
	return true;
}

/** Let go of a text, whatever is in it. */
void Window::drop(Document *document)
{
	if (!document->url().isEmpty()) {
		const QList<View *> views = document->views();
		m_closed += {document->url(), views.isEmpty() ? Cursor::invalid() : views.first()->cursorPosition()};
		m_closed = m_closed.mid(std::max(0, int(m_closed.size()) - CLOSED));
	}
	m_documents.removeOne(document);
	for (Side *side : sides()) {
		side->remove(document);
		if (side->documents().isEmpty() && sides().size() > 1)
			leaveSide(side);
	}
	delete document;
	if (m_documents.isEmpty())
		newText();
	m_later.start();
	m_keep.start();
}

/** Whether these texts can go: they are saved, or the user says so. */
bool Window::mayClose(const QList<Document *> &documents)
{
	if (busy(documents))
		return false;
	QList<QPointer<Document>> changed;
	for (Document *d : documents) {
		if (d->isModified() && !(d->url().isEmpty() && d->isEmpty()))
			changed += d;
	}
	if (changed.isEmpty())
		return true;
	Side *there = m_side;
	for (Side *side : sides()) {
		if (side->holds(changed.first()) && !there->holds(changed.first()))
			there = side;
	}
	setActive(there);
	there->show(changed.first());
	QString text;
	if (changed.size() == 1) {
		text = s("“%1” has changes that are not saved.").arg(nameOf(changed.first()));
	} else {
		text = s("%1 texts have changes that are not saved:\n").arg(changed.size());
		for (const auto &d : std::as_const(changed).mid(0, 12))
			text += s("\n• ") + nameOf(d);
		if (changed.size() > 12)
			text += s("\n• …");
	}
	raiseHere();
	QMessageBox box(QMessageBox::Warning, s("Save the changes?"), text, QMessageBox::Save | QMessageBox::Discard | QMessageBox::Cancel, this);
	box.setTextFormat(Qt::PlainText);
	box.setDefaultButton(QMessageBox::Save);
	if (changed.size() > 1)
		box.button(QMessageBox::Save)->setText(s("Save all"));
	switch (box.exec()) {
	case QMessageBox::Save:
		for (const auto &d : std::as_const(changed)) {
			if (d && !save(d))
				return false;
		}
		return mayClose(documents);	// while a file waited for the password, someone may have written in another
	case QMessageBox::Discard:
		return true;
	default:
		return false;
	}
}

QString Window::nameOf(const Document *document) const
{
	const QUrl url = document->url();
	const QString name = url.fileName();
	if (name.isEmpty()) {
		const QString own = document->property(NAME).toString();
		return own.isEmpty() ? document->documentName() : own;
	}
	const bool twice = std::any_of(m_documents.begin(), m_documents.end(), [&](const Document *d) {
		return d != document && d->url().fileName() == name;
	});
	return Look::plain(twice ? s("%1 (%2)").arg(name, url.adjusted(QUrl::RemoveFilename | QUrl::StripTrailingSlash).fileName()) : name, 80);
}

/** Write the names on the tabs and above the window. */
void Window::titles()
{
	m_later.stop();
	for (Side *side : sides()) {
		for (Document *d : side->documents())
			side->setTitle(d, nameOf(d), d->url().isEmpty() ? QString() : Look::plain(place(d->url())), d->isModified());
	}
	if (const Document *d = document()) {
		setWindowTitle(nameOf(d).replace(s("[*]"), s("[*][*]")) + s("[*]"));
		setWindowModified(d->isModified());
		m_field->setText(d->url().isEmpty() ? QString() : Look::plain(place(d->url())));
		m_field->update();
	}
}

/** Another text is where the keys go. */
void Window::front()
{
	const Document *d = document();
	if (!d)
		return;
	if (!d->url().isEmpty())
		remember(d->url());
	m_tree->setCurrent(d->url().toLocalFile());
	m_later.start();
	m_keep.start();
}

void Window::goTo(Cursor at)
{
	if (at.isValid() && view()) {
		view()->setCursorPosition(at);
		view()->removeSelection();
	}
}

void Window::focusText()
{
	if (View *v = view())
		v->setFocus();
}

void Window::say(const QString &text)
{
	m_side->notice()->say(text);
}

void Window::tabMenu(Document *document, const QPoint &where)
{
	auto *menu = new QMenu(this);
	menu->setAttribute(Qt::WA_DeleteOnClose);
	const QPointer<Document> d = document;
	menu->addAction(QIcon::fromTheme(s("tab-close")), s("Close"), this, [this, d] {
		if (d)
			close(d, m_side);
	});
	QAction *others = menu->addAction(s("Close the others"), this, [this, d] {
		const QList<Document *> all = m_side->documents();
		for (const QPointer<Document> &o : QList<QPointer<Document>>(all.begin(), all.end())) {
			if (o && o != d && !close(o, m_side))
				return;
		}
	});
	others->setEnabled(m_side->documents().size() > 1);
	const QUrl url = document->url();
	menu->addSeparator();
	menu->addAction(QIcon::fromTheme(s("edit-copy-path")), s("Copy the path"), this, [url] {
		QGuiApplication::clipboard()->setText(url.toDisplayString(QUrl::PreferLocalFile));
	})->setEnabled(!url.isEmpty());
	menu->addAction(QIcon::fromTheme(s("document-open-folder")), s("Show in the file manager"), this, [url] {
		KIO::highlightInFileManager({url});
	})->setEnabled(!url.isEmpty());
	menu->popup(where);
}

// Files and folders

void Window::setFolder(const QString &folder)
{
	m_tree->setFolder(folder);
	m_search->setFolder(folder);
	if (!folder.isEmpty()) {
		remember(QUrl::fromLocalFile(folder));
		m_session = true;
	}
	m_wantsSidebar = !folder.isEmpty();
	showPage(0);
	arrange();
	if (m_documents.isEmpty())
		newText();
	front();
}

void Window::askFile()
{
	openSome(Target::of(QFileDialog::getOpenFileUrls(this, s("Open"), start(this))));
}

void Window::askFolder()
{
	const QUrl from = start(this);
	const QString folder = QFileDialog::getExistingDirectory(this, s("Open a folder"), from.isLocalFile() ? from.toLocalFile() : QDir::homePath());
	if (!folder.isEmpty())
		setFolder(QDir(folder).absolutePath());
}

/** The path of a free name in this folder. Empty if there is none. */
QString Window::askName(const QString &title, const QString &folder, const QString &name)
{
	bool yes = false;
	const QString text = QInputDialog::getText(this, title, s("Name"), QLineEdit::Normal, name, &yes).trimmed();
	if (!yes || text.isEmpty() || text == name)
		return {};
	const QFileInfo info(folder + QLatin1Char('/') + text);
	if (text.contains(QLatin1Char('/')) || text == s(".") || text == s("..")) {
		say(s("A name can't have a “/” in it, or be only dots."));
	} else if (info.exists() || info.isSymLink()) {
		say(s("“%1” is there already.").arg(Look::plain(text, 80)));
	} else {
		return info.filePath();
	}
	return {};
}

void Window::newFile(const QString &folder)
{
	const QString path = askName(s("New file"), folder);
	if (path.isEmpty())
		return;
	QFile file(path);
	if (!file.open(QIODevice::WriteOnly | QIODevice::NewOnly)) {
		say(s("The file could not be made: %1").arg(file.errorString()));
		return;
	}
	file.close();
	open({QUrl::fromLocalFile(path)});
}

void Window::newFolder(const QString &folder)
{
	const QString path = askName(s("New folder"), folder);
	if (!path.isEmpty() && !QDir().mkdir(path))
		say(s("The folder could not be made. You may not write there."));
}

void Window::rename(const QString &path)
{
	const auto saved = [this, path] {
		for (const auto &[w, d] : below(path)) {
			if (d->isModified()) {
				say(s("Save “%1” first. Then it can get another name.").arg(nameOf(d)));
				return false;
			}
		}
		return true;
	};
	const QFileInfo info(path);
	if (!saved())
		return;
	const QString to = askName(s("Another name"), info.path(), info.fileName());
	if (to.isEmpty() || !saved())
		return;
	KIO::SimpleJob *job = KIO::rename(QUrl::fromLocalFile(path), QUrl::fromLocalFile(to), KIO::HideProgressInfo);	// never over another file
	connect(job, &KJob::result, this, [this, path, to](KJob *done) {
		if (done->error()) {
			say(done->errorString());
			return;
		}
		for (const auto &[w, d] : below(path)) {
			QList<std::pair<View *, Cursor>> places;
			for (View *v : d->views())
				places += {v, v->cursorPosition()};
			d->setModifiedOnDiskWarning(false);	// that the old name is gone is no news
			d->openUrl(QUrl::fromLocalFile(to + d->url().toLocalFile().mid(path.size())));
			d->setModifiedOnDiskWarning(true);
			for (const auto &[view, at] : std::as_const(places))
				view->setCursorPosition(at);
		}
		if (isInside(QUrl::fromLocalFile(folder()), path))
			setFolder(to + folder().mid(path.size()));
	});
}

void Window::trash(const QString &path)
{
	using Ask = KIO::AskUserActionInterface;
	auto *job = new KIO::DeleteOrTrashJob({QUrl::fromLocalFile(path)}, Ask::Trash, Ask::DefaultConfirmation, qApp);	// it goes on without the window
	KJobWidgets::setWindow(job, this);
	connect(job, &KJob::result, this, [this, path](KJob *done) {
		if (done->error()) {
			if (done->error() != KIO::ERR_USER_CANCELED)
				say(done->errorString());
			return;
		}
		for (const auto &[w, d] : below(path)) {
			if (!d->isModified() && d != w->m_saving)
				w->drop(d);
		}
	});
	job->start();
}

void Window::dragEnterEvent(QDragEnterEvent *event)
{
	if (event->mimeData()->hasUrls())
		event->acceptProposedAction();
}

void Window::dropEvent(QDropEvent *event)
{
	dropped(event);
}

void Window::dropped(QDropEvent *event)
{
	const QList<QUrl> urls = event->mimeData()->urls();
	event->setDropAction(Qt::CopyAction);	// the files stay where they are
	event->accept();
	// Not before the other program knows that it is over: opening can ask something
	QTimer::singleShot(0, this, [this, urls] {
		openSome(Target::of(urls));
	});
}

// The parts around the text

void Window::arrange()
{
	const bool show = m_wantsSidebar && width() >= NARROW;
	m_sidebar->setVisible(show);
	action(s("sidebar"))->setChecked(show);
}

void Window::showPage(int page)
{
	m_page->setCurrentIndex(page);
	m_pages[page]->setChecked(true);
}

void Window::showSidebar(int page)
{
	m_wantsSidebar = true;
	showPage(page);
	m_sidebar->show();	// also in a narrow window, if someone asks for it
	action(s("sidebar"))->setChecked(true);
}

void Window::showTerminal(bool show)
{
	QAction *a = action(s("terminal"));
	if (!show) {
		if (m_terminal) {
			Settings().setValue(s("terminalHeight"), m_down->sizes().at(1));
			m_terminal->hide();
		}
		focusText();
	} else if (m_terminal) {
		m_terminal->show();
		m_terminal->setFocus();
	} else {
		const QUrl url = document()->url();
		const QString where = !folder().isEmpty() ? folder() : url.isLocalFile() ? QFileInfo(url.toLocalFile()).path() : QDir::homePath();
		Terminal *t = Terminal::make(m_down);
		if (!t || !t->start(where, [this, a] {
				if (m_terminal)
					m_terminal->deleteLater();
				m_terminal = nullptr;
				a->setChecked(false);
				focusText();
			})) {
			delete t;
			a->setChecked(false);
			say(s("The terminal did not start. It needs the program Konsole."));
			return;
		}
		m_terminal = t;
		m_down->addWidget(t);
		const int height = std::max(100, Settings().value(s("terminalHeight"), 200).toInt());
		m_down->setSizes({std::max(100, m_down->height() - height), height});
		t->setFocus();
	}
	a->setChecked(show);
}

void Window::resizeEvent(QResizeEvent *event)
{
	QMainWindow::resizeEvent(event);
	const int now = event->size().width(), before = event->oldSize().width();
	if (before > 0 && (now >= NARROW) != (before >= NARROW))
		arrange();
}

void Window::changeEvent(QEvent *event)
{
	if (event->type() == QEvent::ActivationChange && isActiveWindow() && s_windows.removeOne(this))
		s_windows.prepend(this);
	QMainWindow::changeEvent(event);
}

// What was open

void Window::keep()
{
	m_keep.stop();
	writeRecent();
	if (!m_session || !m_waiting.isEmpty())
		return;
	QStringList files;
	int front = 0;
	for (Side *side : sides()) {
		for (const Document *d : side->documents()) {
			if (d->url().isEmpty())
				continue;
			Cursor at(0, 0);
			if (const QVariant later = d->property(AT); later.isValid())
				at = later.value<Cursor>();
			else if (!d->views().isEmpty())
				at = d->views().first()->cursorPosition();
			const QString address = written(d->url());
			if (std::any_of(files.begin(), files.end(), [&](const QString &f) {
					return f.section(QLatin1Char(' '), 1) == address;
				}))
				continue;
			if (d == document())
				front = int(files.size());
			files += s("%1:%2 %3").arg(at.line()).arg(at.column()).arg(address);
		}
	}
	Settings settings;
	const auto put = [&settings](const char *name, const QVariant &value) {
		if (settings.value(s(name)) != value)
			settings.setValue(s(name), value);
	};
	put("session/folder", folder());
	put("session/files", files);
	put("session/front", front);
}

void Window::restore()
{
	m_session = true;
	Settings settings;
	const QString folder = settings.value(s("session/folder")).toString();
	const QStringList files = settings.value(s("session/files")).toStringList();
	const int front = settings.value(s("session/front")).toInt();
	QList<Waiting> before, after;
	Target first;
	for (int i = 0; i < files.size(); ++i) {
		const QString at = files[i].section(QLatin1Char(' '), 0, 0);
		const Target target{QUrl(files[i].section(QLatin1Char(' '), 1)), Cursor(at.section(QLatin1Char(':'), 0, 0).toInt(), at.section(QLatin1Char(':'), 1).toInt())};
		if (!target.url.isValid() || (target.url.isLocalFile() && !QFileInfo(target.url.toLocalFile()).isFile()))
			continue;
		if (i == front)
			first = target;
		else if (i < front)
			before += {target, int(before.size())};
		else
			after += {target, -1};
	}
	// The window shows the text in front at once, and reads the others while nothing else is to do
	m_waiting = before + after;
	if (first.url.isValid())
		open(first);
	if (!folder.isEmpty() && QFileInfo(folder).isDir())
		setFolder(folder);
	if (m_documents.isEmpty())
		newText();
	QTimer::singleShot(0, this, &Window::restoreNext);
}

void Window::restoreNext()
{
	if (m_waiting.isEmpty())
		return;
	const Waiting next = m_waiting.takeFirst();
	const qsizetype count = m_documents.size();
	if (open(next.target, Quietly) == this && m_documents.size() > count) {
		m_side->add(m_documents.last(), next.tab < 0 ? m_side->bar()->count() : std::min(next.tab, m_side->bar()->count()));
		m_later.start();
	}
	QTimer::singleShot(0, this, &Window::restoreNext);
}

void Window::recover()
{
	int found = 0;
	for (const QString &path : Shelf::left()) {
		QFile file(path);
		if (!file.open(QIODevice::ReadOnly))
			continue;
		const QString text = QString::fromUtf8(file.readAll());
		if (text.isEmpty() || newText(text)->findChild<Shelf *>()->keep())
			file.remove();
		found += !text.isEmpty();
	}
	/* Changes in a file are offered when it opens. So those that are not open now have to open too. While the editor
	 * runs a second time, they may be its own. */
	if (!Shelf::isShared()) {
		for (const QString &text : recent()) {
			const QUrl url(text);
			if (url.isLocalFile() && Shelf::hasChanges(url.toLocalFile()) && !find(url))
				open({url});
		}
	}
	if (found)
		m_side->notice()->say(found == 1 ? s("The editor did not end by itself the last time. A text that was not saved is here again.") : s("The editor did not end by itself the last time. %1 texts that were not saved are here again.").arg(found), false);
}

Window *Window::openAll(const QList<Target> &targets, bool ownWindow)
{
	const bool first = s_windows.isEmpty();
	Window *w = nullptr, *front = nullptr;
	QList<Window *> made;
	const auto another = [&] {
		made += w = new Window;
	};
	if (targets.isEmpty()) {
		const bool open = std::any_of(s_windows.begin(), s_windows.end(), [](const Window *other) {
			return other->m_session;
		});
		another();
		if (!open)
			w->restore();
	} else {
		QList<Target> files;
		const auto openThem = [&] {
			Window *there = files.isEmpty() ? nullptr : w->openSome(std::exchange(files, {}));
			if (!there)
				return;
			front = there;	// maybe not the one that was used last
			if (w->m_documents.isEmpty() && w->folder().isEmpty()) {
				made.removeOne(w);
				delete std::exchange(w, there);
			}
		};
		if (!ownWindow && !first)
			w = s_windows.first();
		for (const Target &target : targets) {
			const QFileInfo info(target.url.toLocalFile());
			const QString folder = target.url.isLocalFile() && info.isDir() ? QDir(info.filePath()).absolutePath() : QString();
			if (!w || (!folder.isEmpty() && !w->folder().isEmpty() && w->folder() != folder)) {
				openThem();
				another();
			}
			if (folder.isEmpty()) {
				files += target;
			} else {
				w->setFolder(folder);
				front = w;
			}
		}
		openThem();
	}
	for (Window *each : std::as_const(made)) {
		if (each->m_documents.isEmpty())
			each->newText();
		each->show();
	}
	if (first)
		w->recover();
	if (front)
		w = front;
	w->raiseHere();
	return w;
}

/** Come to the front. */
void Window::raiseHere()
{
	if (isMinimized())
		showNormal();
	show();
	raise();
	activateWindow();	// Qt asks the desktop for the permission, or takes the one that came with the start
}

void Window::closeEvent(QCloseEvent *event)
{
	event->ignore();
	for (const auto *dialog : findChildren<QDialog *>()) {
		if (dialog->isVisible() && dialog->isModal())	// there is a question to answer first
			return;
	}
	if (const QString running = m_terminal ? m_terminal->running() : QString(); !running.isEmpty()) {
		QMessageBox box(QMessageBox::Question, s("Close the window?"), s("“%1” is still running in the terminal of this window. If you close the window, it ends.").arg(Look::plain(running, 60)), QMessageBox::Close | QMessageBox::Cancel, this);
		box.setTextFormat(Qt::PlainText);
		box.setDefaultButton(QMessageBox::Cancel);
		if (box.exec() != QMessageBox::Close)
			return;
	}
	if (!mayClose(m_documents))
		return;
	keep();
	Settings settings;
	if (!isMaximized() && !isFullScreen())
		settings.setValue(s("size"), size());
	if (!m_sidebar->isHidden())
		settings.setValue(s("sidebarWidth"), m_across->sizes().at(0));
	if (m_terminal && !m_terminal->isHidden())
		settings.setValue(s("terminalHeight"), m_down->sizes().at(1));
	s_windows.removeOne(this);
	event->accept();
}
