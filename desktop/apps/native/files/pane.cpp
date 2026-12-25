#include "pane.h"

#include "look.h"
#include "network.h"
#include "previews.h"
#include "start.h"
#include "window.h"

#include <KIO/CopyJob>
#include <KIO/FileUndoManager>
#include <KIO/Global>
#include <KIO/JobUiDelegate>
#include <KJobWidgets>
#include <QAbstractItemView>
#include <QApplication>
#include <QBoxLayout>
#include <QDir>
#include <QFileInfo>
#include <QIcon>
#include <QItemSelectionModel>
#include <QKeyEvent>
#include <QLineEdit>
#include <QPainter>
#include <QRegularExpression>
#include <QToolButton>
#include <QUrlQuery>

#include <cerrno>
#include <sys/stat.h>

using namespace std::chrono_literals;

static const QString SEARCH = QStringLiteral("filenamesearch"), TRASH = QStringLiteral("trash");
static const int MOST_STOPS = 100, FEW = 30;

/** A line in the theme's own color, for the folder that the user works in. */
class Mark : public QWidget
{
public:
	Mark()
	{
		setFixedHeight(2);
	}
	bool active = false;

protected:
	void paintEvent(QPaintEvent *) override
	{
		QPainter(this).fillRect(rect(), active ? palette().color(QPalette::Highlight) : Look::tint(.08));
	}
};

Pane::Pane(KFilePlacesModel *places, QWidget *parent)
	: QWidget(parent)
	, m_model(new FolderModel(parent ? parent->window() : this, this))
	, m_view(new FileView(m_model))
	, m_notice(new Notice)
	, m_empty(Look::label({}, Look::Normal, true))
	, m_places(places)
{
	m_empty->setParent(m_view);
	m_empty->setAlignment(Qt::AlignCenter);
	m_empty->setAttribute(Qt::WA_TransparentForMouseEvents);
	m_empty->hide();

	m_field = new QLineEdit;
	m_field->setClearButtonEnabled(true);
	m_field->addAction(QIcon::fromTheme(QStringLiteral("edit-find")), QLineEdit::LeadingPosition);
	m_field->installEventFilter(this);
	m_contents = new QToolButton;
	m_contents->setText(QStringLiteral("In contents"));
	m_contents->setToolButtonStyle(Qt::ToolButtonTextOnly);
	m_contents->setCheckable(true);
	m_contents->setToolTip(QStringLiteral("Look for the text inside the files, and not in their names"));
	m_hint = Look::label({}, Look::Note);
	auto *line = Look::row(8);
	line->setContentsMargins(14, 4, 8, 4);
	line->addWidget(m_hint, 1);
	line->addWidget(m_contents);
	auto *lines = Look::column(0);
	lines->addLayout(line);
	lines->addWidget(new Line);
	m_searching = new QWidget;
	m_searching->setLayout(lines);
	m_searching->hide();
	connect(m_field, &QLineEdit::textChanged, this, &Pane::searchText);
	connect(m_contents, &QToolButton::toggled, this, &Pane::searchText);

	m_mark = new Mark;
	m_mark->hide();
	auto *all = Look::column(0);
	all->addWidget(m_mark);
	all->addWidget(m_searching);
	all->addWidget(m_notice);
	all->addWidget(m_view, 1);
	setLayout(all);
	setFocusProxy(m_view);
	m_view->setFocusProxy(m_view->view());

	connect(m_model, &FolderModel::busy, this, [this](bool now) {
		if (now)
			m_slow.start(600ms);
		else
			m_slow.stop();
		say();
		Q_EMIT busy(now);
	});
	m_slow.setSingleShot(true);
	connect(&m_slow, &QTimer::timeout, this, &Pane::say);
	connect(m_model, &FolderModel::listed, this, &Pane::arrived);
	connect(m_model, &FolderModel::counted, this, [this] {
		tryChoose();
		say();
		Q_EMIT changed();
	});
	connect(m_model, &FolderModel::failed, this, [this](const QString &message) {
		m_notice->say(message);
	});
	connect(m_model, &FolderModel::redirected, this, [this](const QUrl &url) {
		if (m_at < 0)
			return;
		Network::rememberName(url);
		m_stops[m_at].url = url;
		Q_EMIT moved();
	});
	connect(m_model, &FolderModel::gone, this, &Pane::lookFurther);
	connect(m_model, &FolderModel::renameAsked, this, &Pane::rename);
	connect(m_view, &FileView::changed, this, &Pane::changed);
	connect(m_view, &FileView::back, this, &Pane::back);
	connect(m_view, &FileView::forward, this, &Pane::forward);
	m_trying.setSingleShot(true);
	connect(&m_trying, &QTimer::timeout, this, &Pane::tryChoose);
	m_waiting.setSingleShot(true);
	connect(&m_waiting, &QTimer::timeout, this, [this] {
		m_awaited.clear();
	});
	for (int i = 0; i < m_view->count(); ++i)
		m_view->widget(i)->installEventFilter(this);
}

Pane::~Pane()
{
	delete m_field;	// the window has it, not this
}

QLineEdit *Pane::field() const
{
	return m_field;
}

Start *Pane::start() const
{
	return m_start;
}

FolderModel *Pane::model() const
{
	return m_model;
}

FileView *Pane::view() const
{
	return m_view;
}

Notice *Pane::notice() const
{
	return m_notice;
}

// Where it is

QUrl Pane::url() const
{
	return m_at < 0 ? QUrl() : m_stops[m_at].url;
}

QUrl Pane::folder() const
{
	return isSearch() ? QUrl(QUrlQuery(url()).queryItemValue(QStringLiteral("url"), QUrl::FullyDecoded)) : url();
}

bool Pane::isSearch() const
{
	return url().scheme() == SEARCH;
}

bool Pane::isStart() const
{
	return Start::is(url());
}

bool Pane::isTrash() const
{
	return url().scheme() == TRASH;
}

QString Pane::titleOf(const QUrl &url)
{
	if (url.scheme() == SEARCH)
		return QStringLiteral("Search: %1").arg(Look::plain(QUrlQuery(url).queryItemValue(QStringLiteral("title"), QUrl::FullyDecoded), 40));
	if (url.isLocalFile() && QUrl::fromLocalFile(QDir::homePath()).matches(url, QUrl::StripTrailingSlash))
		return QStringLiteral("Home");
	if (Start::is(url))
		return QStringLiteral("This computer");
	if (url.scheme() == TRASH && url.path().size() < 2)
		return QStringLiteral("Trash");
	if (url.scheme() == QLatin1String("recentlyused"))
		return url.path() == QLatin1String("/locations") ? QStringLiteral("Recent locations") : QStringLiteral("Recent files");
	if (Network::isOverview(url))
		return url.scheme() == QLatin1String("remote") ? QStringLiteral("Network") : QStringLiteral("Shared folders");
	const QString name = url.adjusted(QUrl::StripTrailingSlash).fileName();
	if (!name.isEmpty())
		return Look::plain(name, 60);
	return url.isLocalFile() ? QStringLiteral("System disk") : Look::plain(url.toDisplayString(QUrl::PreferLocalFile), 60);
}

QString Pane::title() const
{
	return titleOf(url());
}

/** Remember what the user saw here. */
void Pane::leave()
{
	if (m_at < 0)
		return;
	m_stops[m_at].current = m_view->current().url();
	m_stops[m_at].scrolled = m_view->scrolled();
}

void Pane::go(const QUrl &target, const QList<QUrl> &choose)
{
	const QUrl url = Network::withName(target.adjusted(QUrl::StripTrailingSlash | QUrl::NormalizePathSegments));
	if (!url.isValid() || url.isEmpty())
		return;
	if (url == this->url()) {
		if (!choose.isEmpty())
			chooseLater(choose);
		return;
	}
	leave();
	m_stops.resize(m_at + 1);
	m_stops.append({url, {}, 0});
	if (m_stops.size() > MOST_STOPS)
		m_stops.removeFirst();
	m_at = int(m_stops.size()) - 1;
	m_awaited = choose;
	m_known.clear();
	show();
}

bool Pane::canGoBack() const
{
	return m_at > 0;
}

bool Pane::canGoForward() const
{
	return m_at + 1 < m_stops.size();
}

bool Pane::canGoUp() const
{
	return isSearch() || url().adjusted(QUrl::StripTrailingSlash).path().size() > 1;
}

void Pane::back()
{
	if (!canGoBack())
		return;
	leave();
	m_awaited.clear();
	--m_at;
	show();
}

void Pane::forward()
{
	if (!canGoForward())
		return;
	leave();
	m_awaited.clear();
	++m_at;
	show();
}

void Pane::up()
{
	if (isSearch())
		go(folder());
	else if (canGoUp())
		go(KIO::upUrl(url()), {url()});
}

void Pane::reload()
{
	leave();
	show(true);
}

void Pane::show(bool again)
{
	const QUrl url = this->url();
	m_arriving = true;
	m_notice->hide();
	m_waiting.stop();
	Previews::self().forget();
	const bool search = isSearch();
	if (search && m_view->mode() == FileView::Tiles) {	// where a file was found shows only in a table
		m_before = FileView::Tiles;
		m_view->setMode(FileView::Details);
	} else if (!search && m_before != m_view->mode() && m_view->property("search").toBool()) {
		m_view->setMode(m_before);
	}
	m_view->setProperty("search", search);
	const bool start = isStart(), focus = isAncestorOf(QApplication::focusWidget());
	if (start && !m_start) {
		m_start = new Start(m_places);
		layout()->addWidget(m_start);
		connect(m_start, &Start::folderAsked, this, [this](const QUrl &url, bool inTab) {
			if (inTab)
				Q_EMIT tabAsked(url);
			else
				go(url);
		});
		connect(m_start, &Start::fileAsked, this, &Pane::fileAsked);
	}
	QWidget *page = start ? static_cast<QWidget *>(m_start) : m_view;
	setFocusProxy(page);
	page->show();
	if (focus)	// before the other one goes, or the focus would wander
		page->setFocus();
	if (start)
		m_view->hide();
	else if (m_start)
		m_start->hide();
	m_view->setShowWhere(search || isTrash() || url.scheme() == QLatin1String("recentlyused"));
	if (!search) {
		m_model->setFilter({});
		m_searching->hide();
		const QSignalBlocker quiet(m_field);
		m_field->clear();
	}
	name();
	if (start) {
		m_model->stop();
		m_arriving = false;
		m_start->refresh();
		say();
	} else {
		m_model->open(url, again);
	}
	Q_EMIT moved();
}

/** The folder is listed: go back to what the user saw here. */
void Pane::arrived()
{
	say();
	if (!m_arriving || m_at < 0)
		return;
	m_arriving = false;
	const Stop &stop = m_stops[m_at];
	QItemSelectionModel *selection = m_view->selection();
	if (!m_awaited.isEmpty()) {
		tryChoose();
	} else if (const QModelIndex i = m_model->find(stop.current); i.isValid()) {
		selection->setCurrentIndex(i, QItemSelectionModel::NoUpdate);
		m_view->scrollBack(stop.scrolled);
	}
	if (!selection->currentIndex().isValid() && m_model->rowCount())
		selection->setCurrentIndex(m_model->index(0, 0), QItemSelectionModel::NoUpdate);
}

/** The folder was deleted or its disk is gone: go to the next one above that exists. */
void Pane::lookFurther()
{
	const QUrl was = url();
	QUrl next = was;
	do {
		const QUrl above = KIO::upUrl(next);
		if (above == next || !above.isValid())
			break;
		next = above;
	} while (next.isLocalFile() && !QFileInfo(next.toLocalFile()).isDir());
	if (!next.isLocalFile())
		next = QUrl::fromLocalFile(QDir::homePath());
	go(next);
	m_notice->say(QStringLiteral("“%1” is not there any more.").arg(titleOf(was)), false);
}

// What was just made

void Pane::chooseLater(const QList<QUrl> &urls)
{
	expect();
	m_awaited = urls;
	m_waiting.start(4s);
	tryChoose();
}

void Pane::expect()
{
	m_awaited.clear();
	const QList<QUrl> chosen = m_view->chosen().urlList();
	m_known = QSet<QUrl>(chosen.begin(), chosen.end());
}

void Pane::made(const QUrl &url)
{
	m_awaited += url;
	m_waiting.start(4s);
	if (m_awaited.size() < FEW)
		tryChoose();
	else if (!m_trying.isActive())	// looking through a large folder for each of its files would take longer than copying them
		m_trying.start(1s);
}

void Pane::tryChoose()
{
	if (m_awaited.isEmpty() || m_arriving)
		return;
	// Whoever chose another file meanwhile keeps it, or the next key, such as Delete, would mean the wrong one
	const QList<QUrl> now = m_view->chosen().urlList();
	const QSet<QUrl> chosen(now.begin(), now.end()), awaited(m_awaited.begin(), m_awaited.end());
	QSet<QUrl> here;
	for (const int row : m_model->rows(m_awaited))
		here.insert(m_model->item(m_model->index(row, 0)).url());
	if (std::any_of(chosen.begin(), chosen.end(), [&](const QUrl &url) {
			return !m_known.contains(url) && !awaited.contains(url);
		}) || (!chosen.isEmpty() && std::any_of(here.begin(), here.end(), [&](const QUrl &url) {	// only some of those that came
			return m_known.contains(url) && !chosen.contains(url);
		}))) {
		m_awaited.clear();
		return;
	}
	QList<QUrl> there;	// the first that came is where the keys go on
	for (const QUrl &url : std::as_const(m_awaited)) {
		if (here.contains(url))
			there.append(url);
	}
	if (there.isEmpty())
		return;
	m_known += QSet<QUrl>(there.begin(), there.end());
	m_view->choose(there);
	if (there.size() == m_awaited.size() && !m_waiting.isActive())
		m_awaited.clear();
}

void Pane::rename(const KFileItem &item, const QString &name)
{
	if (name == QLatin1String(".") || name == QLatin1String("..") || name.contains(QChar::Null)) {
		m_notice->say(QStringLiteral("A file cannot have the name “%1”.").arg(Look::plain(name, 40)));
		return;
	}
	if (item.url().isLocalFile()) {
		// KIO would not say why it fails. Only the disk itself knows: those of Windows count letters, not bytes
		struct stat s;
		const QString folder = item.url().adjusted(QUrl::RemoveFilename).toLocalFile();
		if (lstat(QFile::encodeName(folder + KIO::encodeFileName(name)).constData(), &s) && errno == ENAMETOOLONG) {
			m_notice->say(QStringLiteral("This name is too long. Please choose a shorter one."));
			return;
		}
	}
	expect();
	QUrl to = item.url().adjusted(QUrl::RemoveFilename);
	to.setPath(to.path() + KIO::encodeFileName(name));
	KIO::CopyJob *job = KIO::moveAs(item.url(), to, KIO::HideProgressInfo);	// it asks before it replaces another file
	KJobWidgets::setWindow(job, window());
	job->uiDelegate()->setAutoErrorHandlingEnabled(true);
	KIO::FileUndoManager::self()->recordJob(KIO::FileUndoManager::Rename, {item.url()}, to, job);
	Window::latest(job);
	// Only once it has its name: the file that already has it must not end up chosen, and then deleted
	connect(job, &KIO::CopyJob::copyingDone, this, [this](KIO::Job *, const QUrl &from, const QUrl &now) {
		m_model->renamed(from, now);
		made(now);
	});
}

// Search

void Pane::find()
{
	m_searching->show();
	Q_EMIT changed();
	const QSignalBlocker quiet(m_field);
	if (isSearch())
		m_field->setText(QUrlQuery(url()).queryItemValue(QStringLiteral("title"), QUrl::FullyDecoded));
	m_field->setFocus();
	m_field->selectAll();
	say();
}

/** The field says where it looks. */
void Pane::name()
{
	m_field->setPlaceholderText(isStart() ? QStringLiteral("Search your files") : QStringLiteral("Search %1").arg(titleOf(folder())));
	m_field->setAccessibleName(m_field->placeholderText());
}

bool Pane::isFinding() const
{
	return !m_searching->isHidden();
}

void Pane::setMark(bool show, bool active)
{
	m_mark->setVisible(show);
	static_cast<Mark *>(m_mark)->active = active;
	m_mark->update();
}

void Pane::endSearch()
{
	if (isSearch()) {
		if (canGoBack() && (m_stops[m_at - 1].url == folder() || Start::is(m_stops[m_at - 1].url)))
			back();
		else
			go(folder());
	} else {
		m_model->setFilter({});
		m_searching->hide();
		const QSignalBlocker quiet(m_field);
		m_field->clear();
	}
	setFocus();
	say();
	Q_EMIT changed();
}

/** While the user types, the files in this folder are sorted out at once. */
void Pane::searchText()
{
	if (!isSearch())
		m_model->setFilter(m_contents->isChecked() ? QString() : m_field->text());
	say();
}

/** Look in this folder and in all below it. */
void Pane::searchBelow()
{
	const QString text = m_field->text();
	const QUrl from = isStart() ? QUrl::fromLocalFile(QDir::homePath()) : folder();
	if (text.isEmpty() || !from.isValid())
		return;
	const bool contents = m_contents->isChecked(), pattern = !contents && (text.contains(QLatin1Char('*')) || text.contains(QLatin1Char('?')));
	const QString wanted = pattern ? QRegularExpression::wildcardToRegularExpression(text, QRegularExpression::NonPathWildcardConversion) : QRegularExpression::escape(text);
	QUrlQuery query;
	const auto add = [&query](const char *name, const QString &value) {
		query.addQueryItem(QString::fromLatin1(name), QString::fromLatin1(QUrl::toPercentEncoding(value)));
	};
	add("search", wanted);
	add("url", from.url());
	add("title", text);
	if (contents)
		add("checkContent", QStringLiteral("yes"));
	if (m_model->showsHidden())
		add("includeHidden", QStringLiteral("yes"));
	QUrl url;
	url.setScheme(SEARCH);
	url.setPath(QStringLiteral("/"));
	url.setQuery(query);
	m_model->setFilter({});
	if (isSearch() && url != this->url()) {	// a corrected search takes the place of the last one
		m_stops[m_at].url = url;
		m_awaited.clear();
		show();
	} else {
		go(url);
	}
}

/** Say why there is nothing to see, and what the search does. */
void Pane::say()
{
	QString text;
	if (m_model->rowCount() || isStart()) {
		// the files speak for themselves
	} else if (m_model->isBusy()) {
		if (!m_slow.isActive())
			text = isSearch() ? QStringLiteral("Searching …") : QStringLiteral("Reading …");
	} else if (isSearch()) {
		text = QStringLiteral("Nothing found");
	} else if (!m_model->filter().isEmpty()) {
		text = QStringLiteral("No name in this folder has “%1” in it").arg(Look::plain(m_model->filter(), 60));
	} else if (m_at >= 0 && Network::isOverview(url())) {
		text = QStringLiteral("No other computer shows itself here");
	} else if (m_notice->isHidden() && m_at >= 0) {
		text = isTrash() ? QStringLiteral("The trash is empty") : QStringLiteral("This folder is empty");
	}
	m_empty->setText(text);
	m_empty->setVisible(!text.isEmpty());
	m_empty->setGeometry(m_view->rect().adjusted(24, 40, -24, -24));
	m_empty->raise();

	if (m_searching->isHidden())
		return;
	QString hint;
	if (isSearch())
		hint = m_model->isBusy() ? QStringLiteral("Searching below %1. Esc stops.").arg(titleOf(folder())) : QStringLiteral("Found below %1. Esc goes back.").arg(titleOf(folder()));
	else if (m_field->text().isEmpty())
		hint = QStringLiteral("Type a part of the name, or a pattern such as *.pdf");
	else if (isStart())
		hint = m_contents->isChecked() ? QStringLiteral("Press Enter to look inside all your files") : QStringLiteral("Press Enter to look through all your files");
	else
		hint = m_contents->isChecked() ? QStringLiteral("Press Enter to look inside the files here and in all folders below") : QStringLiteral("Press Enter to look in all folders below as well");
	m_hint->setText(hint);
}

bool Pane::eventFilter(QObject *watched, QEvent *event)
{
	if (event->type() == QEvent::FocusIn) {
		Q_EMIT touched();
		if (watched == m_field && m_searching->isHidden())
			find();
	}
	if (event->type() == QEvent::FocusOut && watched == m_field && m_field->text().isEmpty() && !isSearch()) {
		// Whoever only came by leaves nothing behind
		if (const auto why = static_cast<QFocusEvent *>(event)->reason(); why == Qt::MouseFocusReason || why == Qt::TabFocusReason || why == Qt::BacktabFocusReason) {
			m_searching->hide();
			Q_EMIT changed();
		}
	}
	if (event->type() == QEvent::KeyPress) {
		const auto *key = static_cast<QKeyEvent *>(event);
		if (watched == m_field) {
			switch (key->key()) {
			case Qt::Key_Return:
			case Qt::Key_Enter:
				searchBelow();
				return true;
			case Qt::Key_Escape:
				endSearch();
				return true;
			case Qt::Key_Down:
				if (isStart())
					break;
				m_view->setFocus();
				if (!m_view->selection()->hasSelection() && m_model->rowCount())
					m_view->choose({m_model->item(m_model->index(0, 0)).url()});
				return true;
			default:
				break;
			}
		} else if (key->key() == Qt::Key_Escape && !m_searching->isHidden() && m_view->view()->hasFocus()) {
			endSearch();
			return true;
		}
	}
	return QWidget::eventFilter(watched, event);
}

void Pane::resizeEvent(QResizeEvent *event)
{
	QWidget::resizeEvent(event);
	m_empty->setGeometry(m_view->rect().adjusted(24, 40, -24, -24));
}
