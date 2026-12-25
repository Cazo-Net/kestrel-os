#include "start.h"

#include "look.h"
#include "model.h"
#include "shape.h"

#include <KFilePlacesModel>
#include <KRecentDocument>
#include <QAbstractButton>
#include <QApplication>
#include <QBoxLayout>
#include <QDir>
#include <QDirIterator>
#include <QFileInfo>
#include <QGridLayout>
#include <QKeyEvent>
#include <QPainter>
#include <QPushButton>
#include <QScrollBar>
#include <QStandardPaths>
#include <QStorageInfo>
#include <QtConcurrentRun>

using namespace std::chrono_literals;

static const int WIDEST = 1000, SIDE = 24, GAP = 12;
static const int HERO = 192;
static const int FOLDER = 168, DISK = 250;	// the least width of a tile
static const int MOST_RECENT = 6;
static const int MOST_COUNTED = 10000;	// more than this is only "many"

/** How full a disk is. Nearly full stands out. */
static void drawBar(QPainter *p, const QRectF &box, qreal full)
{
	p->setRenderHint(QPainter::Antialiasing);
	p->setPen(Qt::NoPen);
	p->setBrush(Look::tint(.13));
	p->drawRoundedRect(box, box.height() / 2, box.height() / 2);
	QRectF used = box;
	used.setWidth(std::max(box.height(), box.width() * std::clamp(full, 0., 1.)));
	p->setBrush(full > .9 ? Look::warning() : QApplication::palette().color(QPalette::Active, QPalette::Highlight));
	p->drawRoundedRect(used, box.height() / 2, box.height() / 2);
}

static QColor quiet()
{
	return Look::over(.6);
}

/** What can be pressed on this page. The line of the focus is only for people who use the keyboard. */
class Pressed : public QAbstractButton
{
public:
	Pressed()
	{
		setCursor(Qt::PointingHandCursor);
		setFocusPolicy(Qt::StrongFocus);
		setAttribute(Qt::WA_Hover);
	}
	std::function<void()> middle;	// a click with the middle button

protected:
	void focusInEvent(QFocusEvent *event) override
	{
		if (event->reason() != Qt::ActiveWindowFocusReason)
			m_keyboard = event->reason() == Qt::TabFocusReason || event->reason() == Qt::BacktabFocusReason || event->reason() == Qt::ShortcutFocusReason;
		QAbstractButton::focusInEvent(event);
	}
	void keyPressEvent(QKeyEvent *event) override
	{
		if (event->key() == Qt::Key_Return || event->key() == Qt::Key_Enter)
			click();
		else
			QAbstractButton::keyPressEvent(event);
	}
	void mouseReleaseEvent(QMouseEvent *event) override
	{
		if (event->button() == Qt::MiddleButton && middle && rect().contains(event->position().toPoint()))
			middle();
		else
			QAbstractButton::mouseReleaseEvent(event);
	}
	bool reached() const
	{
		return m_keyboard && hasFocus();
	}

private:
	bool m_keyboard = false;
};

/** The large card at the top: how much room is left where the user's files are. */
class Start::Hero : public QWidget
{
public:
	Hero()
		: m_open(new QPushButton(QStringLiteral("Open your files")))
	{
		// Large letters need more than the picture does.
		const int needed = 18 + QFontMetrics(large()).height() + fontMetrics().height() + 28 + m_open->sizeHint().height() + 24;
		setFixedHeight(std::max(HERO, needed));
		m_open->setDefault(true);
		m_open->setFocusPolicy(Qt::StrongFocus);
		auto *across = Look::row(0);
		across->setContentsMargins(32, 0, 0, 24);
		across->addWidget(m_open, 0, Qt::AlignBottom);
		across->addStretch(1);
		setLayout(across);
	}
	QPushButton *button() const
	{
		return m_open;
	}
	void say(const Space &space)
	{
		m_space = space;
		update();
	}
	QString words() const
	{
		return m_space.size > 0 ? QStringLiteral("%1 free").arg(Look::size(m_space.free)) : QStringLiteral("This computer");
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
		if (const QPixmap light = Look::light(QStringLiteral("glide"), height(), devicePixelRatioF()); !light.isNull()) {
			p.setOpacity(.3 + .7 * std::clamp((width() - 520) / 260., 0., 1.));	// in a narrow window the words stand on the picture
			p.drawPixmap(QPointF(box.right() - light.deviceIndependentSize().width(), 0), light);
			p.setOpacity(1);
		}
		p.restore();
		const int wide = std::min(380, width() - 64);
		p.setFont(large());
		p.setPen(Look::over(1));
		const int line = p.fontMetrics().height();
		p.drawText(QRect(32, 18, wide, line), Qt::AlignLeft | Qt::AlignVCenter | Qt::TextSingleLine, words());
		if (m_space.size <= 0)
			return;
		p.setFont(QApplication::font());
		p.setPen(quiet());
		const int small = std::max(22, p.fontMetrics().height());
		p.drawText(QRect(32, 18 + line, wide, small), Qt::AlignLeft | Qt::AlignVCenter | Qt::TextSingleLine, QStringLiteral("of %1 on this computer").arg(Look::size(m_space.size)));
		drawBar(&p, QRectF(32, 18 + line + small + 10, wide, 6), 1 - qreal(m_space.free) / qreal(m_space.size));
	}

private:
	static QFont large()
	{
		QFont font = Look::font(Look::Title);
		font.setPointSizeF(QApplication::font().pointSizeF() * 2.1);
		return font;
	}
	QPushButton *const m_open;
	Space m_space;
};

/** A folder or a disk. */
class Start::Tile : public Pressed
{
public:
	Tile(const QIcon &icon, const QString &name, const QString &path, bool disk)
		: path(path), m_icon(icon), m_disk(disk)
	{
		setText(name);
		setAccessibleName(name);
		setFixedHeight(std::max(disk ? 86 : 72, 2 * fontMetrics().height() + (disk ? 38 : 24)));
		setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Fixed);
	}
	void say(const QString &note, qreal full = -1)
	{
		m_note = note;
		m_full = full;
		setAccessibleDescription(note);
		update();
	}
	QString note() const
	{
		return m_note;
	}
	const QString path;

protected:
	void paintEvent(QPaintEvent *) override
	{
		QPainter p(this);
		Look::card(&p, rect(), 14, 22, isDown() ? .06 : underMouse() ? .035 : 0, 0, reached());
		const int size = 40, left = 16 + size + 14;
		m_icon.paint(&p, QRect(16, (height() - size) / 2, size, size));
		const QFont strong = Look::font(Look::Strong), small = Look::font(Look::Note);
		const QFontMetrics name(strong), note(small);
		const int wide = width() - left - 18;
		int y = (height() - name.height() - note.height() - (m_full >= 0 ? 12 : 0)) / 2;
		p.setFont(strong);
		p.setPen(Look::over(1));
		p.drawText(QRect(left, y, wide, name.height()), Qt::AlignLeft | Qt::AlignVCenter | Qt::TextSingleLine, name.elidedText(text(), Qt::ElideMiddle, wide));
		y += name.height();
		if (m_full >= 0) {
			drawBar(&p, QRectF(left, y + 4, wide, 5), m_full);
			y += 12;
		}
		p.setFont(small);
		p.setPen(quiet());
		p.drawText(QRect(left, y, wide, note.height()), Qt::AlignLeft | Qt::AlignVCenter | Qt::TextSingleLine, note.elidedText(m_note, Qt::ElideRight, wide));
	}

private:
	const QIcon m_icon;
	const bool m_disk;
	QString m_note;
	qreal m_full = -1;
};

/** A file that was open not long ago. */
class Start::Recent : public Pressed
{
public:
	explicit Recent(const KFileItem &item)
		: m_icon(FolderModel::icon(item)), m_folder(Look::plain(QFileInfo(item.localPath()).path().replace(QDir::homePath(), QStringLiteral("~"))))
	{
		setText(Look::plain(item.name()));
		setAccessibleName(text());
		setAccessibleDescription(m_folder);
		setFixedHeight(std::max(44, fontMetrics().height() + 12));
		setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Fixed);
	}

protected:
	void paintEvent(QPaintEvent *) override
	{
		QPainter p(this);
		if (underMouse() || reached()) {
			p.setRenderHint(QPainter::Antialiasing);
			const QPainterPath path = ::Shape::outline(QRectF(rect()).adjusted(.5, .5, -.5, -.5), 8, 10);
			p.fillPath(path, Look::tint(.07));
			if (reached())
				p.strokePath(path, QPen(palette().color(QPalette::Highlight), 1));
		}
		m_icon.paint(&p, QRect(10, (height() - 28) / 2, 28, 28));
		const int left = 50, half = (width() - left - 14) * 6 / 10;
		p.setFont(font());
		p.setPen(Look::over(1));
		p.drawText(QRect(left, 0, half - 12, height()), Qt::AlignLeft | Qt::AlignVCenter | Qt::TextSingleLine, fontMetrics().elidedText(text(), Qt::ElideMiddle, half - 12));
		p.setPen(quiet());
		const int rest = width() - left - 14 - half;
		p.drawText(QRect(left + half, 0, rest, height()), Qt::AlignLeft | Qt::AlignVCenter | Qt::TextSingleLine, fontMetrics().elidedText(m_folder, Qt::ElideMiddle, rest));
	}

private:
	const QIcon m_icon;
	const QString m_folder;
};

static QLabel *heading(const QString &text)
{
	QLabel *l = Look::label(text, Look::Strong);
	l->setContentsMargins(2, 10, 0, 0);
	return l;
}

Start::Start(KFilePlacesModel *model, QWidget *parent)
	: QScrollArea(parent), m_model(model), m_page(new QWidget), m_hero(new Hero), m_folders(new QGridLayout), m_disks(new QGridLayout), m_recent(new QWidget)
{
	setFrameShape(NoFrame);
	setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
	setFocusPolicy(Qt::StrongFocus);
	setAccessibleName(QStringLiteral("This computer"));
	auto *all = Look::column(GAP);
	all->setContentsMargins(0, SIDE, 0, SIDE);
	all->addWidget(m_hero);
	all->addWidget(heading(QStringLiteral("Your folders")));
	all->addLayout(m_folders);
	all->addWidget(heading(QStringLiteral("Disks")));
	all->addLayout(m_disks);
	for (QGridLayout *grid : {m_folders, m_disks})
		grid->setSpacing(GAP);
	auto *recent = Look::column(GAP);
	recent->addWidget(heading(QStringLiteral("Open not long ago")));
	auto *card = new Card;
	m_rows = Look::column(0);
	m_rows->setContentsMargins(8, 8, 8, 8);
	card->setLayout(m_rows);
	recent->addWidget(card);
	m_recent->setLayout(recent);
	m_recent->hide();
	all->addWidget(m_recent);
	all->addStretch(1);
	m_page->setLayout(all);
	auto *middle = new QWidget;	// keeps the page in the middle of a wide window
	auto *across = Look::row(0);
	across->addStretch(1);
	across->addWidget(m_page);
	across->addStretch(1);
	middle->setLayout(across);
	middle->setAutoFillBackground(false);
	setWidget(middle);
	setWidgetResizable(true);
	viewport()->setAutoFillBackground(false);

	connect(m_hero->button(), &QPushButton::clicked, this, [this] {
		Q_EMIT folderAsked(QUrl::fromLocalFile(QDir::homePath()), false);
	});
	m_soon.setSingleShot(true);
	connect(&m_soon, &QTimer::timeout, this, &Start::build);
	connect(&m_look, &QFutureWatcherBase::finished, this, &Start::looked);
	const auto later = [this] {
		if (isVisible())
			m_soon.start(200ms);
	};
	connect(m_model, &QAbstractItemModel::rowsInserted, this, later);
	connect(m_model, &QAbstractItemModel::rowsRemoved, this, later);
	connect(m_model, &QAbstractItemModel::dataChanged, this, later);
	connect(m_model, &KFilePlacesModel::setupDone, this, [this, later](const QModelIndex &index, bool success) {
		const bool wanted = m_opening.isValid() && index == m_opening;
		if (wanted)
			m_opening = QPersistentModelIndex();
		if (wanted && success && isVisible())
			Q_EMIT folderAsked(m_model->url(index), false);
		else
			later();
	});
}

QUrl Start::url()
{
	return QUrl(QStringLiteral("start:/"));
}

bool Start::is(const QUrl &url)
{
	return url.scheme() == QLatin1String("start");
}

void Start::refresh()
{
	m_soon.start(0ms);
}

/** Can take a while, when a folder is large or a disk sleeps. */
Start::Found Start::look(const QStringList &folders, const QStringList &disks, const QList<QUrl> &recent)
{
	Found found;
	for (const QString &path : folders) {
		int n = 0;
		if (const QFileInfo folder(path); !folder.isReadable())
			n = -1;
		else
			for (QDirIterator i(path, QDir::AllEntries | QDir::NoDotAndDotDot | QDir::System); i.hasNext() && n <= MOST_COUNTED; ++n)
				i.next();
		found.counts.insert(path, n);
	}
	for (const QString &path : disks) {
		if (const QStorageInfo disk(path); disk.isValid() && disk.isReady() && disk.bytesTotal() > 0)
			found.spaces.insert(path, {disk.bytesAvailable(), disk.bytesTotal()});
	}
	for (const QUrl &url : recent) {
		if (found.recent.size() == MOST_RECENT)
			break;
		if (QFileInfo(url.toLocalFile()).isFile())
			found.recent += url;
	}
	return found;
}

static void empty(QLayout *layout)
{
	while (QLayoutItem *item = layout->takeAt(0)) {
		if (QWidget *w = item->widget()) {
			w->hide();
			w->deleteLater();	// it may be the one that was just clicked
		}
		delete item;
	}
}

void Start::build()
{
	// Folders. Who has none of a kind, or keeps all in the home folder, does not see it
	QStringList folders;
	QList<Tile *> tiles;
	const struct {
		QStandardPaths::StandardLocation where;
		const char *icon;
	} usual[] = {{QStandardPaths::DesktopLocation, "user-desktop"}, {QStandardPaths::DocumentsLocation, "folder-documents"}, {QStandardPaths::DownloadLocation, "folder-downloads"},
				 {QStandardPaths::PicturesLocation, "folder-pictures"}, {QStandardPaths::MusicLocation, "folder-music"}, {QStandardPaths::MoviesLocation, "folder-videos"}};
	for (const auto &u : usual) {
		const QString path = QDir::cleanPath(QStandardPaths::writableLocation(u.where));
		if (path == QDir::homePath() || folders.contains(path) || !QFileInfo(path).isDir())
			continue;
		folders += path;
		tiles += new Tile(QIcon::fromTheme(QString::fromLatin1(u.icon), QIcon::fromTheme(QStringLiteral("folder"))), Look::plain(QFileInfo(path).fileName(), 60), path, false);
	}
	QStringList kept;
	for (const Tile *t : std::as_const(m_folderTiles))
		kept += t->path;
	if (kept == folders) {	// the same as before: nothing moves, and the keyboard stays where it is
		qDeleteAll(tiles);
	} else {
		empty(m_folders);
		m_folderTiles = tiles;
		for (Tile *t : std::as_const(tiles)) {
			const QUrl url = QUrl::fromLocalFile(t->path);
			connect(t, &QAbstractButton::clicked, this, [this, url] {
				Q_EMIT folderAsked(url, false);
			});
			t->middle = [this, url] {
				Q_EMIT folderAsked(url, true);
			};
		}
	}

	// Disks, with the names that the list at the left has for them
	QStringList disks = {QDir::homePath()};
	empty(m_disks);
	m_diskTiles.clear();
	const auto disk = [&](const QIcon &icon, const QString &name, const QString &path) {
		auto *t = new Tile(icon, name, path, true);
		if (!path.isEmpty())
			disks += path;
		m_diskTiles += t;
		return t;
	};
	bool system = false;
	for (int row = 0; row < m_model->rowCount(); ++row) {
		const QModelIndex index = m_model->index(row, 0);
		const auto group = m_model->groupType(index);
		if ((group != KFilePlacesModel::DevicesType && group != KFilePlacesModel::RemovableDevicesType) || m_model->isHidden(index))
			continue;
		const QUrl url = m_model->url(index);
		if (m_model->setupNeeded(index)) {
			Tile *t = disk(m_model->icon(index), Look::plain(m_model->text(index), 60), {});
			t->say(QStringLiteral("Open to connect it"));
			connect(t, &QAbstractButton::clicked, this, [this, t, place = QPersistentModelIndex(index)] {
				if (!place.isValid())
					return;
				t->say(QStringLiteral("Connecting …"));
				m_opening = place;
				m_model->requestSetup(place);
			});
		} else if (url.isLocalFile()) {
			system = system || url.path() == QLatin1String("/");
			disk(m_model->icon(index), Look::plain(m_model->text(index), 60), QDir::cleanPath(url.toLocalFile()));
		}
	}
	if (!system) {
		m_diskTiles.prepend(new Tile(QIcon::fromTheme(QStringLiteral("drive-harddisk")), QStringLiteral("System disk"), QStringLiteral("/"), true));
		disks += QStringLiteral("/");
	}
	for (Tile *t : std::as_const(m_diskTiles)) {
		if (t->path.isEmpty())
			continue;
		const QUrl url = QUrl::fromLocalFile(t->path);
		connect(t, &QAbstractButton::clicked, this, [this, url] {
			Q_EMIT folderAsked(url, false);
		});
		t->middle = [this, url] {
			Q_EMIT folderAsked(url, true);
		};
	}
	m_columns = {};
	arrange();
	fill();

	QList<QUrl> recent = KRecentDocument::recentUrls();
	std::reverse(recent.begin(), recent.end());	// KDE's list begins with the oldest
	recent.removeIf([](const QUrl &url) {
		return !url.isLocalFile();
	});
	m_look.setFuture(QtConcurrent::run(&Start::look, folders, disks, recent));
}

/** Say what is known. */
void Start::fill()
{
	m_hero->say(m_found.spaces.value(QDir::homePath()));
	for (Tile *t : std::as_const(m_folderTiles)) {
		if (!m_found.counts.contains(t->path))
			continue;
		const int n = m_found.counts.value(t->path);
		t->say(n < 0 ? QStringLiteral("Not yours to read") : n == 0 ? QStringLiteral("Empty") : n == 1 ? QStringLiteral("1 item") : n > MOST_COUNTED ? QStringLiteral("More than %L1 items").arg(MOST_COUNTED) : QStringLiteral("%L1 items").arg(n));
	}
	for (Tile *t : std::as_const(m_diskTiles)) {
		if (const Space s = m_found.spaces.value(t->path); s.size > 0)
			t->say(QStringLiteral("%1 free of %2").arg(Look::size(s.free), Look::size(s.size)), 1 - qreal(s.free) / qreal(s.size));
	}
}

void Start::looked()
{
	if (m_look.isCanceled() || !m_look.future().resultCount())
		return;
	const QList<QUrl> before = m_found.recent;
	m_found = m_look.result();
	fill();
	if (before == m_found.recent)
		return;
	empty(m_rows);
	for (const QUrl &url : std::as_const(m_found.recent)) {
		const KFileItem item(url);
		auto *r = new Recent(item);
		connect(r, &QAbstractButton::clicked, this, [this, item] {
			Q_EMIT fileAsked(item);
		});
		m_rows->addWidget(r);
	}
	m_recent->setVisible(!m_found.recent.isEmpty());
}

/** So many tiles side by side as fit. The width is always that beside a scroll bar, or the bar would come and go. */
void Start::arrange()
{
	const int room = std::clamp(width() - 2 * SIDE - verticalScrollBar()->sizeHint().width(), 200, WIDEST);
	m_page->setFixedWidth(room);
	const auto put = [room](QGridLayout *grid, const QList<Tile *> &tiles, int least, int &before) {
		const int most = std::max(1, (room + GAP) / (least + GAP)), count = std::max(1, int(tiles.size()));
		// Three and three look better than five and one. A single tile does not take the whole width
		const int rows = (count + most - 1) / most, columns = rows > 1 ? (count + rows - 1) / rows : most;
		if (columns == before)
			return;
		for (int i = 0; i < std::max(columns, grid->columnCount()); ++i)
			grid->setColumnStretch(i, i < columns);
		before = columns;
		for (int i = 0; i < tiles.size(); ++i)
			grid->addWidget(tiles[i], i / columns, i % columns);
	};
	put(m_folders, m_folderTiles, FOLDER, m_columns[0]);
	put(m_disks, m_diskTiles, DISK, m_columns[1]);
}

void Start::resizeEvent(QResizeEvent *event)
{
	QScrollArea::resizeEvent(event);
	arrange();
}

/** Who comes here with the keyboard is at the first folder at once. */
void Start::focusInEvent(QFocusEvent *event)
{
	QScrollArea::focusInEvent(event);
	if (event->reason() == Qt::TabFocusReason)
		m_hero->button()->setFocus(event->reason());
}

void Start::changeEvent(QEvent *event)
{
	if (event->type() == QEvent::PaletteChange)
		update();
	QScrollArea::changeEvent(event);
}

QStringList Start::words() const
{
	QStringList all = {m_hero->words()};
	for (const QList<Tile *> &tiles : {m_folderTiles, m_diskTiles}) {
		for (const Tile *t : tiles)
			all += t->text() + QStringLiteral(": ") + t->note();
	}
	for (int i = 0; i < m_rows->count(); ++i)
		all += static_cast<Recent *>(m_rows->itemAt(i)->widget())->text();
	return all;
}
