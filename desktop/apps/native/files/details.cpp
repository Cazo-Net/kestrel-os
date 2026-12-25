#include "details.h"

#include "look.h"
#include "model.h"
#include "pane.h"
#include "picture.h"
#include "previews.h"

#include <KIO/FileSystemFreeSpaceJob>
#include <QApplication>
#include <QBoxLayout>
#include <QClipboard>
#include <QEvent>
#include <QFileInfo>
#include <QGridLayout>
#include <QPainter>
#include <QPointer>
#include <QPushButton>
#include <QtConcurrentRun>
#include <cerrno>
#include <unistd.h>

using namespace std::chrono_literals;

static const int ICON = 96;
static const QString INSPECTOR = QStringLiteral("/usr/bin/valcon-inspector");

/** Whether the disk takes no changes, such as a card with its lock on. KDE only looks at who the file belongs to. */
static bool isLocked(const KFileItem &item)
{
	return item.isLocalFile() && ::access(QFile::encodeName(item.localPath()).constData(), W_OK) != 0 && errno == EROFS;
}

/** The picture of what is in the file, or its icon. */
class Details::Preview : public QWidget
{
public:
	explicit Preview(const KFileItem &item)
		: m_item(item), m_icon(FolderModel::icon(item))
	{
		QSizePolicy policy(QSizePolicy::Ignored, QSizePolicy::Fixed);
		policy.setHeightForWidth(true);
		setSizePolicy(policy);
		connect(&Previews::self(), &Previews::ready, this, [this](const QUrl &url) {
			if (url == m_item.url())
				look();
		});
	}

	bool hasHeightForWidth() const override
	{
		return true;
	}

	int heightForWidth(int width) const override
	{
		if (m_pixmap.isNull())
			return ICON + 16;
		const QSize s = m_pixmap.size() / devicePixelRatio();
		return s.scaled(QSize(width, width).boundedTo(s), Qt::KeepAspectRatio).height() + 16;
	}

	QSize sizeHint() const override
	{
		return {200, heightForWidth(width())};
	}

	void look()
	{
		const int size = std::min(PICTURE_LARGEST, qCeil(480 * devicePixelRatio()));
		m_pixmap = Previews::self().get(m_item, size);
		if (const auto *found = Previews::self().find(m_item, size); found && whenFound)
			whenFound(*found);
		updateGeometry();
		update();
	}

	std::function<void(const Previews::Picture &)> whenFound;

protected:
	void paintEvent(QPaintEvent *) override
	{
		QPainter p(this);
		const QRect room = rect().adjusted(0, 0, 0, -16);
		if (m_pixmap.isNull()) {
			m_icon.paint(&p, {(width() - ICON) / 2, 0, ICON, ICON});
			return;
		}
		QRect where({}, (m_pixmap.size() / devicePixelRatio()).scaled(room.size().boundedTo(m_pixmap.size() / devicePixelRatio()), Qt::KeepAspectRatio));
		where.moveCenter(room.center());
		p.setRenderHint(QPainter::SmoothPixmapTransform);
		p.drawPixmap(where, m_pixmap);
		if (m_pixmap.hasAlphaChannel())
			return;
		p.setPen(Look::tint(.14));
		p.drawRect(where.adjusted(0, 0, -1, -1));
	}

private:
	const KFileItem m_item;
	const QIcon m_icon;
	QPixmap m_pixmap;
};

Details::Details(QWidget *parent)
	: QScrollArea(parent)
{
	setFrameShape(NoFrame);
	setWidgetResizable(true);
	setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
	setMinimumWidth(200);
	viewport()->setAutoFillBackground(false);
	m_soon.setSingleShot(true);
	connect(&m_soon, &QTimer::timeout, this, &Details::build);
	connect(&m_look, &QFutureWatcherBase::finished, this, &Details::looked);
	connect(&m_hashing, &QFutureWatcherBase::finished, this, &Details::hashed);
	connect(&m_hashing, &QFutureWatcherBase::progressValueChanged, this, [this](int percent) {
		if (m_hash)
			m_hash->setText(QStringLiteral("SHA-256: %1 %").arg(percent));
	});
}

void Details::show(const KFileItemList &items, const KFileItem &folder, const QString &summary)
{
	const bool same = items == m_items && folder == m_folder;
	const bool changed = items.isEmpty() ? !folder.cmp(m_folder) : items.size() == 1 && !items.first().cmp(m_items.value(0));
	m_items = items;
	m_folder = folder;
	m_summary = summary;
	if (!same)
		m_soon.start(widget() ? 60ms : 0ms);	// who walks through a list does not read all of it
	else if (changed)
		m_soon.start(400ms);	// a file that is being written changes all the time
	else if (m_count)
		m_count->setText(summary);
}

QLabel *Details::add(const QString &name, const QString &value, QGridLayout *grid)
{
	if (value.isEmpty())
		return nullptr;
	const int row = grid->rowCount();
	auto *n = Look::label(name, Look::Note), *v = Look::label(value);
	n->setWordWrap(false);
	n->setContentsMargins(0, 2, 0, 0);	// its letters are smaller, and stand on the same line this way
	v->setTextInteractionFlags(Qt::TextSelectableByMouse);
	grid->addWidget(n, row, 0, Qt::AlignTop);
	grid->addWidget(v, row, 1);
	return v;
}

void Details::build()
{
	m_hashing.cancel();
	m_look.cancel();
	m_preview = nullptr;
	m_odd = nullptr;
	m_facts = nullptr;
	m_count = m_text = m_sum = m_same = nullptr;
	m_hash = nullptr;
	m_path.clear();

	auto *page = new QWidget;
	auto *around = Look::column(0);
	around->setContentsMargins(12, 12, 12, 12);
	page->setLayout(around);
	page->setAutoFillBackground(false);
	auto *card = new Card;
	auto *all = Look::column(10);
	all->setContentsMargins(16, 18, 16, 20);
	card->setLayout(all);
	around->addWidget(card);
	around->addStretch(1);

	const KFileItem item = m_items.size() == 1 ? m_items.first() : m_items.isEmpty() ? m_folder : KFileItem();
	if (!item.isNull()) {
		m_preview = new Preview(item);
		all->addWidget(m_preview);
	}
	const QString name = m_items.size() > 1 ? QStringLiteral("%1 chosen").arg(m_items.size()) : m_items.isEmpty() ? Pane::titleOf(m_folder.url()) : Look::shown(item.text());
	auto *title = Look::label(name, Look::Heading);
	title->setTextInteractionFlags(Qt::TextSelectableByMouse);
	QSizePolicy wraps(QSizePolicy::Ignored, QSizePolicy::Preferred);
	wraps.setHeightForWidth(true);
	title->setSizePolicy(wraps);
	all->addWidget(title);
	m_odd = Look::column(6);
	all->addLayout(m_odd);
	m_facts = new QGridLayout;
	m_facts->setHorizontalSpacing(12);
	m_facts->setVerticalSpacing(6);
	m_facts->setColumnStretch(1, 1);
	all->addLayout(m_facts);

	if (m_items.size() > 1) {
		m_count = Look::label(m_summary, Look::Normal, true);
		all->addWidget(m_count);
	} else if (!item.isNull()) {
		const bool chosen = !m_items.isEmpty();
		add(QStringLiteral("Kind"), item.mimeComment(), m_facts);
		if (!item.isDir())
			add(QStringLiteral("Size"), Look::size(qint64(item.size())), m_facts);
		else if (!chosen)
			m_count = add(QStringLiteral("Holds"), m_summary, m_facts);
		add(QStringLiteral("Changed"), Look::moment(item.time(KFileItem::ModificationTime)), m_facts);
		if (item.isLink())
			add(QStringLiteral("Link to"), Look::shown(item.linkDest()), m_facts);
		if (!item.user().isEmpty())
			add(QStringLiteral("Owner"), item.user(), m_facts);
		if (item.permissions() != KFileItem::Unknown)
			add(QStringLiteral("You can"), !item.isReadable() ? QStringLiteral("not read it") : isLocked(item) ? QStringLiteral("only read it, because the disk is write-protected") : item.isWritable() ? QStringLiteral("read and change it") : QStringLiteral("only read it"), m_facts);

		bool local = false;
		const QString path = item.mostLocalUrl(&local).toLocalFile();
		if (local && item.isRegularFile() && !item.isSlow()) {
			m_path = path;
			m_text = Look::label({}, Look::Fixed, true);
			QFont small = m_text->font();
			small.setPointSizeF(small.pointSizeF() * .75);
			m_text->setFont(small);
			m_text->setWordWrap(false);
			m_text->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Preferred);
			m_text->setTextInteractionFlags(Qt::TextSelectableByMouse);
			m_text->hide();
			auto *buttons = Look::row(8);
			m_hash = new QPushButton(QStringLiteral("SHA-256"));
			m_hash->setToolTip(QStringLiteral("Work out the file's checksum, to compare it with the one from its publisher"));
			connect(m_hash, &QPushButton::clicked, this, [this, path] {
				showHash(path);
			});
			buttons->addWidget(m_hash);
			if (QFileInfo::exists(INSPECTOR)) {
				auto *analyze = new QPushButton(QStringLiteral("Analyze"));
				analyze->setToolTip(QStringLiteral("Look for signs of malware with Fahson, the inspector. The file is not run and does not leave this computer."));
				connect(analyze, &QPushButton::clicked, this, [this, path] {
					Q_EMIT this->analyze(path);
				});
				buttons->addWidget(analyze);
			}
			buttons->addStretch(1);
			all->addLayout(buttons);
			m_sum = Look::label({}, Look::Fixed);
			m_sum->setTextInteractionFlags(Qt::TextSelectableByMouse);
			m_sum->setAccessibleName(QStringLiteral("SHA-256"));
			m_sum->setSizePolicy(wraps);
			m_sum->hide();
			m_same = Look::label({}, Look::Note);
			m_same->hide();
			all->addWidget(m_sum);
			all->addWidget(m_same);
			all->addWidget(m_text);
			m_look.setFuture(QtConcurrent::run(&Facts::look, path));
		} else if (item.isRegularFile()) {
			warn(Facts::oddities(item.name(), {}));	// reading it can take a while on a server
		} else if (item.isDir() && !item.isSlow() && local) {
			auto *grid = m_facts;
			QPointer<QWidget> still = page;
			auto *job = KIO::fileSystemFreeSpace(item.url());
			connect(job, &KJob::result, this, [this, job, grid, still] {
				if (still && !job->error())
					add(QStringLiteral("Free"), QStringLiteral("%1 of %2").arg(Look::size(qint64(job->availableSize())), Look::size(qint64(job->size()))), grid);
			});
		}
		m_preview->whenFound = [this](const Previews::Picture &found) {
			m_preview->whenFound = nullptr;
			if (!found.full.isEmpty())
				add(QStringLiteral("Picture"), QStringLiteral("%1 × %2").arg(found.full.width()).arg(found.full.height()), m_facts);
			if (found.pages)
				add(QStringLiteral("Pages"), QString::number(found.pages), m_facts);
		};
		m_preview->look();
	}
	setWidget(page);
}

void Details::warn(const QStringList &odd)
{
	for (const QString &text : odd) {
		auto *line = Look::label(text);
		QPalette p = line->palette();
		p.setColor(QPalette::WindowText, Look::warning());
		line->setPalette(p);
		m_odd->addWidget(line);
	}
}

/** The beginning of the file was read. */
void Details::looked()
{
	if (m_look.isCanceled() || !m_text || !m_look.future().resultCount())
		return;
	const Facts::Look found = m_look.result();
	warn(found.odd);
	if (found.odd.isEmpty())
		add(QStringLiteral("Really a"), found.contents, m_facts);
	add(QStringLiteral("Came from"), found.origin, m_facts);
	if (!found.text.isEmpty()) {
		m_text->setText(found.text);
		m_text->show();
	}
}

void Details::showHash(const QString &path)
{
	if (m_hashing.isRunning()) {
		m_hashing.cancel();
		m_hash->setText(QStringLiteral("SHA-256"));
		return;
	}
	m_hash->setText(QStringLiteral("SHA-256: 0 %"));
	m_hashing.setFuture(QtConcurrent::run(&Facts::hash, path));
}

void Details::hashed()
{
	if (!m_hash || m_hashing.isCanceled() || !m_hashing.future().resultCount())
		return;
	const QString sum = m_hashing.result();
	m_hash->setText(QStringLiteral("SHA-256"));
	m_sum->show();
	if (sum.isEmpty()) {
		m_sum->setText(QStringLiteral("The file cannot be read."));
		return;
	}
	QString broken = sum;	// a label breaks a line only where it may, so give it places for that
	for (qsizetype i = broken.size() - 8; i > 0; i -= 8)
		broken.insert(i, QLatin1Char(' '));
	m_sum->setText(broken);
	const QString copied = QApplication::clipboard()->text().left(500).trimmed().toLower().section(QLatin1Char(' '), 0, 0);
	const bool is = copied.size() == 64 && std::all_of(copied.cbegin(), copied.cend(), [](QChar c) {
		return (c >= QLatin1Char('0') && c <= QLatin1Char('9')) || (c >= QLatin1Char('a') && c <= QLatin1Char('f'));
	});
	m_same->setText(!is ? QStringLiteral("Copy the checksum from the publisher and press the button again to compare them.")
						: copied == sum ? QStringLiteral("The same as the checksum that you copied.")
										: QStringLiteral("Not the same as the checksum that you copied. This is another file than its publisher means."));
	QPalette p = m_same->palette();
	p.setColor(m_same->foregroundRole(), is && copied != sum ? Look::warning() : QApplication::palette().color(is ? QPalette::WindowText : QPalette::PlaceholderText));
	m_same->setPalette(p);
	m_same->show();
}

QString Details::words() const
{
	QStringList all;
	if (widget()) {
		for (const QLabel *l : widget()->findChildren<QLabel *>()) {
			if (!l->isHidden())
				all += l->text();
		}
	}
	return all.join(QLatin1Char('\n'));
}

void Details::changeEvent(QEvent *event)
{
	if (event->type() == QEvent::PaletteChange && widget())
		m_soon.start(0ms);
	QScrollArea::changeEvent(event);
}
