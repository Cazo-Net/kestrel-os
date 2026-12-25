#include "model.h"

#include "look.h"
#include "previews.h"

#include <KDirLister>
#include <KIO/Job>
#include <KIconUtils>
#include <KUrlMimeData>
#include <QCoreApplication>
#include <QDir>
#include <QFileInfo>
#include <QFileSystemWatcher>
#include <QIcon>
#include <QLocale>
#include <QMimeData>
#include <QRegularExpression>
#include <algorithm>
#include <numeric>

using namespace std::chrono_literals;

static const int FEW = 16;	// so many new files find their place one by one

/** One for all folders, because each needs a place in the kernel's short list. */
static QFileSystemWatcher &watcher()
{
	static auto *w = new QFileSystemWatcher(qApp);
	return *w;
}

static QHash<QString, int> s_watched;	// how many models show a folder

/** Names are in the order of the user's language, also where Valcon's words are in English. */
static QLocale alphabet()
{
	const QLocale own = QLocale::system().collation();
	return own.language() == QLocale::C ? QLocale(QLocale::English) : own;	// C has no order for people
}

FolderModel::FolderModel(QWidget *window, QObject *parent)
	: QAbstractTableModel(parent)
	, m_lister(new KDirLister(this))
	, m_collator(alphabet())
{
	m_collator.setNumericMode(true);
	m_collator.setCaseSensitivity(Qt::CaseInsensitive);
	m_lister->setMainWindow(window);
	m_lister->setAutoErrorHandlingEnabled(false);
	m_lister->setDelayedMimeTypes(true);
	m_counting.setSingleShot(true);
	connect(&m_counting, &QTimer::timeout, this, &FolderModel::counted);
	m_quiet.setSingleShot(true);
	connect(&m_quiet, &QTimer::timeout, this, &FolderModel::compare);
	connect(&watcher(), &QFileSystemWatcher::directoryChanged, this, [this](const QString &path) {
		if (path == m_watched)
			m_quiet.start(1500ms);
	});

	connect(m_lister, &KCoreDirLister::itemsAdded, this, [this](const QUrl &, const KFileItemList &items) {
		add(items);
	});
	connect(m_lister, &KCoreDirLister::itemsDeleted, this, &FolderModel::remove);
	connect(m_lister, &KCoreDirLister::refreshItems, this, &FolderModel::change);
	connect(m_lister, &KCoreDirLister::clear, this, &FolderModel::clear);
	connect(m_lister, &KCoreDirLister::redirection, this, [this](const QUrl &, const QUrl &url) {
		Q_EMIT redirected(url);
	});
	connect(m_lister, &KCoreDirLister::started, this, [this] {
		m_busy = true;
		Q_EMIT busy(true);
	});
	const auto ended = [this] {
		m_busy = false;
		Q_EMIT busy(false);
	};
	connect(m_lister, &KCoreDirLister::completed, this, [this, ended] {
		ended();
		watch();
		Q_EMIT listed();
		m_counting.start();
	});
	connect(m_lister, &KCoreDirLister::canceled, this, ended);
	connect(m_lister, &KCoreDirLister::jobError, this, [this](KIO::Job *job) {
		const QString host = m_lister->url().host();
		// This is what KIO says when an SSH connection breaks, and it asks for a report to KDE
		const bool broken = job->error() == KIO::ERR_INTERNAL && !host.isEmpty();
		Q_EMIT failed(broken ? QStringLiteral("The connection to %1 broke. Press F5 to try again.").arg(Look::plain(host)) : job->errorString());
	});
	connect(&Previews::self(), &Previews::ready, this, [this](const QUrl &url) {
		if (const int r = row(url); r >= 0)
			Q_EMIT dataChanged(index(r, Name), index(r, Name), {PictureRole, Qt::DecorationRole});
	});
}

FolderModel::~FolderModel()
{
	m_lister->disconnect(this);
	unwatch();
}

void FolderModel::unwatch()
{
	if (!m_watched.isEmpty() && !--s_watched[m_watched]) {
		s_watched.remove(m_watched);
		watcher().removePath(m_watched);
	}
	m_watched.clear();
}

/** KIO tells what changes in a folder, but it compares times in whole seconds. So it misses a file
 * that comes or goes right after another one. Once it is quiet, look whether all is well. */
void FolderModel::watch()
{
	const QString now = url().isLocalFile() ? url().toLocalFile() : QString();
	if (now == m_watched)
		return;
	unwatch();
	m_watched = now;
	if (!now.isEmpty() && !s_watched[now]++)
		watcher().addPath(now);
}

void FolderModel::compare()
{
	const QStringList names = QDir(m_watched).entryList(QDir::AllEntries | QDir::Hidden | QDir::System | QDir::NoDotAndDotDot, QDir::Unsorted);
	const QSet<QString> there(names.begin(), names.end());
	const KFileItemList known = m_lister->items(KCoreDirLister::AllItems);
	const bool same = there.size() == known.size() && std::all_of(known.begin(), known.end(), [&there](const KFileItem &item) {
		return there.contains(item.name());
	});
	if (!same && !m_busy && QFileInfo(m_watched).isDir())
		m_lister->updateDirectory(url());
}

void FolderModel::open(const QUrl &url, bool again)
{
	if (!again)
		m_ranked = url.scheme() == QLatin1String("recentlyused");
	m_lister->openUrl(url, again ? KCoreDirLister::Reload : KCoreDirLister::NoFlags);
}

void FolderModel::stop()
{
	m_lister->stop();
	unwatch();
	clear();
}

QUrl FolderModel::url() const
{
	return m_lister->url();
}

KFileItem FolderModel::folder() const
{
	return m_lister->rootItem();
}

bool FolderModel::isBusy() const
{
	return m_busy;
}

KFileItem FolderModel::item(const QModelIndex &index) const
{
	return index.isValid() && size_t(index.row()) < m_entries.size() ? m_entries[index.row()].item : KFileItem();
}

int FolderModel::row(const QUrl &url) const
{
	const auto found = std::find_if(m_entries.cbegin(), m_entries.cend(), [&url](const Entry &e) {
		return e.item.url() == url;
	});
	return found == m_entries.cend() ? -1 : int(found - m_entries.cbegin());
}

QModelIndex FolderModel::find(const QUrl &url) const
{
	return index(row(url), Name);
}

QList<int> FolderModel::rows(const QList<QUrl> &urls) const
{
	const QSet<QUrl> wanted(urls.begin(), urls.end());
	QList<int> found;
	for (int i = 0; i < int(m_entries.size()) && found.size() < wanted.size(); ++i) {
		if (wanted.contains(m_entries[i].item.url()))
			found.append(i);
	}
	return found;
}

KFileItemList FolderModel::items() const
{
	KFileItemList all;
	all.reserve(m_entries.size());
	for (const Entry &e : m_entries)
		all.append(e.item);
	return all;
}

FolderModel::Count FolderModel::count() const
{
	Count c;
	for (const Entry &e : m_entries) {
		if (e.folder) {
			++c.folders;
		} else {
			++c.files;
			c.bytes += std::max<qint64>(e.size, 0);
		}
	}
	return c;
}

// The order

FolderModel::Entry FolderModel::make(const KFileItem &item) const
{
	const QString name = Look::shown(item.text());
	QString where = item.entry().stringValue(KIO::UDSEntry::UDS_EXTRA);	// in the trash: where it was
	if (where.isEmpty() || item.url().scheme() != QLatin1String("trash"))
		where = item.url().isLocalFile() ? item.url().toLocalFile() : item.url().path();
	where.truncate(std::max<qsizetype>(where.lastIndexOf(QLatin1Char('/')), 1));
	const QString home = QDir::homePath();
	if (where == home || where.startsWith(home + QLatin1Char('/')))
		where.replace(0, home.size(), QStringLiteral("~"));
	return {item, m_collator.sortKey(name), name, Look::shown(where), item.isDir() ? -1 : qint64(item.size()),
		item.time(KFileItem::ModificationTime).toSecsSinceEpoch(), item.name().section(QLatin1Char('-'), -1).toInt(), item.isDir(), item.isHidden()};	// KIO puts the rank behind the name
}

bool FolderModel::fits(const KFileItem &item) const
{
	return m_filter.isEmpty() || item.text().contains(m_wanted);
}

/** Folders come first and hidden files last, whichever way the rest is sorted. */
bool FolderModel::before(const Entry &a, const Entry &b) const
{
	if (m_ranked)
		return a.rank < b.rank;
	if (a.folder != b.folder)
		return a.folder;
	if (a.hidden != b.hidden)
		return b.hidden;
	const auto compare = [](auto x, auto y) {
		return x < y ? -1 : x > y ? 1 : 0;
	};
	int way = 0;
	switch (m_column) {
	case Size:
		way = compare(a.size, b.size);
		break;
	case Modified:
		way = compare(a.time, b.time);
		break;
	case Kind:
		way = a.item.mimeComment().localeAwareCompare(b.item.mimeComment());
		break;
	case Where:
		way = m_collator.compare(a.where, b.where);
		break;
	default:
		break;
	}
	if (way)
		return m_order == Qt::AscendingOrder ? way < 0 : way > 0;
	way = a.key.compare(b.key);
	if (!way)
		way = a.item.url().toString().compare(b.item.url().toString());	// names that differ only in case, or in several folders
	return m_order == Qt::AscendingOrder || m_column != Name ? way < 0 : way > 0;
}

/** Sort everything. Selections and the current file stay where they belong. */
void FolderModel::order()
{
	const int n = int(m_entries.size());
	std::vector<int> from(n), to(n);
	std::iota(from.begin(), from.end(), 0);
	const auto less = [this](int a, int b) {
		return before(m_entries[a], m_entries[b]);
	};
	if (std::is_sorted(from.begin(), from.end(), less))
		return;
	Q_EMIT layoutAboutToBeChanged({}, VerticalSortHint);
	std::stable_sort(from.begin(), from.end(), less);
	std::vector<Entry> sorted;
	sorted.reserve(n);
	for (int i = 0; i < n; ++i) {
		to[from[i]] = i;
		sorted.push_back(std::move(m_entries[from[i]]));
	}
	m_entries = std::move(sorted);
	const QModelIndexList old = persistentIndexList();
	QModelIndexList now;
	now.reserve(old.size());
	for (const QModelIndex &i : old)
		now.append(index(to[i.row()], i.column()));
	changePersistentIndexList(old, now);
	Q_EMIT layoutChanged({}, VerticalSortHint);
}

int FolderModel::sortColumn() const
{
	return m_column;
}

Qt::SortOrder FolderModel::sortOrder() const
{
	return m_order;
}

void FolderModel::sort(int column, Qt::SortOrder order)
{
	if (column < 0 || column >= Columns || (column == m_column && order == m_order && !m_ranked))
		return;
	m_ranked = false;
	m_column = column;
	m_order = order;
	this->order();
}

// What KIO tells

void FolderModel::add(const KFileItemList &items)
{
	std::vector<Entry> added;
	added.reserve(items.size());
	QSet<QUrl> there;	// what a search found comes a second time, if a file is deleted while it still runs
	if (url().scheme() == QLatin1String("filenamesearch")) {
		for (const Entry &e : m_entries)
			there.insert(e.item.url());
	}
	for (const KFileItem &item : items) {
		if (fits(item) && !there.contains(item.url()))
			added.push_back(make(item));
	}
	if (added.empty())
		return;
	const auto less = [this](const Entry &a, const Entry &b) {
		return before(a, b);
	};
	const int old = int(m_entries.size()), more = int(added.size());
	if (old && more <= FEW) {
		for (Entry &e : added) {
			const auto place = std::upper_bound(m_entries.begin(), m_entries.end(), e, less);
			const int r = int(place - m_entries.begin());
			beginInsertRows({}, r, r);
			m_entries.insert(place, std::move(e));
			endInsertRows();
		}
	} else {
		if (!old)
			std::stable_sort(added.begin(), added.end(), less);
		beginInsertRows({}, old, old + more - 1);
		m_entries.insert(m_entries.end(), std::make_move_iterator(added.begin()), std::make_move_iterator(added.end()));
		endInsertRows();
		if (old)
			order();
	}
	m_counting.start();
}

void FolderModel::remove(const KFileItemList &items)
{
	QSet<QUrl> urls;
	urls.reserve(items.size());
	for (const KFileItem &item : items)
		urls.insert(item.url());
	for (int last = int(m_entries.size()) - 1; last >= 0; --last) {
		if (!urls.contains(m_entries[last].item.url()))
			continue;
		int first = last;
		while (first > 0 && urls.contains(m_entries[first - 1].item.url()))
			--first;
		beginRemoveRows({}, first, last);
		m_entries.erase(m_entries.begin() + first, m_entries.begin() + last + 1);
		endRemoveRows();
		last = first;
	}
	m_counting.start();
	if (urls.contains(url()))
		Q_EMIT gone();
}

void FolderModel::change(const QList<QPair<KFileItem, KFileItem>> &items)
{
	QHash<QUrl, int> rows;
	if (items.size() > FEW) {
		rows.reserve(m_entries.size());
		for (int r = 0; r < int(m_entries.size()); ++r)
			rows.insert(m_entries[r].item.url(), r);
	}
	KFileItemList left, come;
	bool moved = false;
	for (const auto &[old, now] : items) {
		const int r = rows.isEmpty() ? row(old.url()) : rows.value(old.url(), -1);
		if (r < 0) {
			if (fits(now) && !now.isNull() && now.url() != url())	// a new name that fits the filter
				come.append(now);
		} else if (!fits(now)) {
			left.append(old);
		} else {
			m_entries[r] = make(now);
			moved = moved || (r > 0 && !before(m_entries[r - 1], m_entries[r])) || (r + 1 < int(m_entries.size()) && !before(m_entries[r], m_entries[r + 1]));
			Q_EMIT dataChanged(index(r, 0), index(r, Columns - 1));
		}
	}
	if (moved)
		order();
	if (!left.isEmpty())
		remove(left);
	if (!come.isEmpty())
		add(come);
	m_counting.start();
}

void FolderModel::renamed(const QUrl &from, const QUrl &to)
{
	const int r = url().scheme() == QLatin1String("filenamesearch") ? row(from) : -1;	// in a folder, KIO tells that itself, also on a server
	if (r < 0)
		return;
	KFileItem now(to);
	if (!to.isLocalFile()) {	// its address alone doesn't say that it is a folder, or how large
		now = m_entries[r].item;
		now.setUrl(to);
	}
	change({{m_entries[r].item, now}});
}

void FolderModel::forgetGone()
{
	if (url().scheme() != QLatin1String("filenamesearch"))
		return;
	KFileItemList left;
	for (const Entry &e : m_entries) {
		if (const QUrl &file = e.item.url(); file.isLocalFile() && !e.item.isSlow()) {
			const QFileInfo info(file.toLocalFile());
			if (!info.exists() && !info.isSymLink())
				left.append(e.item);
		}
	}
	if (!left.isEmpty())
		remove(left);
}

void FolderModel::clear()
{
	if (m_entries.empty())
		return;
	beginResetModel();
	m_entries.clear();
	endResetModel();
	m_counting.start();
}

// What to show

void FolderModel::setFilter(const QString &text)
{
	if (text == m_filter)
		return;
	m_filter = text;
	const bool pattern = text.contains(QLatin1Char('*')) || text.contains(QLatin1Char('?'));
	m_wanted = QRegularExpression(pattern ? QRegularExpression::wildcardToRegularExpression(text, QRegularExpression::NonPathWildcardConversion)
										  : QRegularExpression::escape(text),
								  QRegularExpression::CaseInsensitiveOption);
	std::vector<Entry> kept;
	for (const KFileItem &item : m_lister->items()) {
		if (fits(item))
			kept.push_back(make(item));
	}
	std::stable_sort(kept.begin(), kept.end(), [this](const Entry &a, const Entry &b) {
		return before(a, b);
	});
	beginResetModel();
	m_entries = std::move(kept);
	endResetModel();
	m_counting.start();
}

QString FolderModel::filter() const
{
	return m_filter;
}

void FolderModel::setShowHidden(bool show)
{
	if (show == m_lister->showHiddenFiles())
		return;
	m_lister->setShowHiddenFiles(show);
	m_lister->emitChanges();
}

bool FolderModel::showsHidden() const
{
	return m_lister->showHiddenFiles();
}

void FolderModel::setPictures(int pixels)
{
	m_pictures = pixels;
}

void FolderModel::setCut(const QSet<QUrl> &urls)
{
	if (urls == m_cut)
		return;
	m_cut = urls;
	if (!m_entries.empty())
		Q_EMIT dataChanged(index(0, Name), index(int(m_entries.size()) - 1, Name), {CutRole});
}

int FolderModel::rowCount(const QModelIndex &parent) const
{
	return parent.isValid() ? 0 : int(m_entries.size());
}

int FolderModel::columnCount(const QModelIndex &parent) const
{
	return parent.isValid() ? 0 : Columns;
}

QString FolderModel::iconName(const KFileItem &item)
{
	const QString name = item.iconName();
	if (!name.contains(QLatin1Char('/')))
		return name;
	return item.isDir() ? QStringLiteral("folder") : QStringLiteral("application-x-desktop");
}

QIcon FolderModel::icon(const KFileItem &item)
{
	QIcon icon = QIcon::fromTheme(iconName(item));
	if (icon.isNull())
		icon = QIcon::fromTheme(item.isDir() ? QStringLiteral("folder") : QStringLiteral("text-x-generic"));
	const QStringList marks = item.overlays();
	return marks.isEmpty() ? icon : KIconUtils::addOverlays(icon, marks);
}

QVariant FolderModel::data(const QModelIndex &index, int role) const
{
	if (!index.isValid() || size_t(index.row()) >= m_entries.size())
		return {};
	const Entry &e = m_entries[index.row()];
	switch (role) {
	case Qt::DisplayRole:
		switch (index.column()) {
		case Name:
			return e.name;
		case Where:
			return e.where;
		case Size:
			return e.size < 0 ? QString() : Look::size(e.size);
		case Modified:
			return e.time > 0 ? Look::moment(QDateTime::fromSecsSinceEpoch(e.time)) : QString();
		case Kind:
			return e.item.mimeComment();
		}
		break;
	case Qt::EditRole:
		return e.item.name();
	case Qt::DecorationRole:
		if (index.column() == Name)
			return icon(e.item);
		break;
	case PictureRole:
		if (index.column() == Name && m_pictures && !e.folder)
			return Previews::self().get(e.item, m_pictures);
		break;
	case CutRole:
		return m_cut.contains(e.item.url());
	case ItemRole:
		return QVariant::fromValue(e.item);
	case Qt::TextAlignmentRole:
		if (index.column() == Size)
			return int(Qt::AlignRight | Qt::AlignVCenter);
		break;
	case Qt::ToolTipRole: {
		// A tip can be HTML, and then a file's name could be as well
		QStringList lines = {e.name, e.item.mimeComment()};
		if (e.size >= 0)
			lines += Look::size(e.size);
		if (e.item.isLink())
			lines += QStringLiteral("Link to %1").arg(Look::shown(e.item.linkDest()));
		QString html;
		for (const QString &line : lines)
			html += QStringLiteral("<div>%1</div>").arg(line.toHtmlEscaped());
		return QString(QStringLiteral("<html>%1</html>").arg(html));
	}
	default:
		break;
	}
	return {};
}

QVariant FolderModel::headerData(int section, Qt::Orientation orientation, int role) const
{
	static const char *const names[] = {"Name", "Folder", "Size", "Changed", "Kind"};
	if (orientation != Qt::Horizontal || section < 0 || section >= Columns)
		return {};
	if (role == Qt::DisplayRole)
		return QString::fromLatin1(names[section]);
	if (role == Qt::TextAlignmentRole)
		return int((section == Size ? Qt::AlignRight : Qt::AlignLeft) | Qt::AlignVCenter);
	return {};
}

bool FolderModel::setData(const QModelIndex &index, const QVariant &value, int role)
{
	const KFileItem item = this->item(index);
	const QString name = value.toString();
	if (role != Qt::EditRole || item.isNull() || name.isEmpty() || name == item.name())
		return false;
	Q_EMIT renameAsked(item, name);
	return true;
}

Qt::ItemFlags FolderModel::flags(const QModelIndex &index) const
{
	const KFileItem item = this->item(index);
	if (item.isNull())
		return Qt::ItemIsDropEnabled;
	Qt::ItemFlags f = Qt::ItemIsEnabled | Qt::ItemIsSelectable | Qt::ItemIsDragEnabled | Qt::ItemNeverHasChildren;
	if (item.isDir())
		f |= Qt::ItemIsDropEnabled;
	if (index.column() == Name && item.url().scheme() != QLatin1String("trash"))
		f |= Qt::ItemIsEditable;
	return f;
}

QStringList FolderModel::mimeTypes() const
{
	return KUrlMimeData::mimeDataTypes();
}

QMimeData *FolderModel::mimeData(const KFileItemList &items)
{
	QList<QUrl> urls, local;
	bool all = true;
	for (const KFileItem &item : items) {
		urls.append(item.url());
		bool is = false;
		local.append(item.mostLocalUrl(&is));
		all = all && is;
	}
	auto *data = new QMimeData;
	KUrlMimeData::setUrls(urls, local, data);
	if (all)
		KUrlMimeData::exportUrlsToPortal(data);	// so that apps in a sandbox can read what is dropped on them
	return data;
}

QMimeData *FolderModel::mimeData(const QModelIndexList &indexes) const
{
	KFileItemList items;
	for (const QModelIndex &i : indexes) {
		if (i.column() == Name)
			items.append(item(i));
	}
	return mimeData(items);
}

Qt::DropActions FolderModel::supportedDragActions() const
{
	return Qt::CopyAction | Qt::MoveAction | Qt::LinkAction;
}
