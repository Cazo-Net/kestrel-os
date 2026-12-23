#include "quick.h"

#include "look.h"
#include "model.h"
#include "picture.h"
#include "previews.h"

#include <QBoxLayout>
#include <QKeyEvent>
#include <QPainter>
#include <QPlainTextEdit>
#include <QPushButton>
#include <QScreen>
#include <QStackedWidget>
#include <QTextDocument>
#include <QToolButton>
#include <QtConcurrentRun>

static const int ICON = 128;
static const int AIR = 16;	// around what is in the file
static const int STEPS = 512;	// pictures are asked for in few sizes, so that dragging the edge does not draw each one

/** The picture as large as it fits, or the icon of the file. */
class Quick::Picture : public QWidget
{
public:
	Picture()
	{
		setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Ignored);
	}

	void set(const QPixmap &pixmap, const QIcon &icon)
	{
		m_pixmap = pixmap;
		m_icon = icon;
		update();
	}

protected:
	void paintEvent(QPaintEvent *) override
	{
		QPainter p(this);
		if (m_pixmap.isNull()) {
			m_icon.paint(&p, {(width() - ICON) / 2, (height() - ICON) / 2, ICON, ICON});
			return;
		}
		const QSizeF there = QSizeF(m_pixmap.size()) / devicePixelRatio();
		const QSizeF fits = there.scaled(there.boundedTo(size() - QSize(2 * AIR, 2 * AIR)), Qt::KeepAspectRatio);
		p.setRenderHint(QPainter::SmoothPixmapTransform);
		p.drawPixmap(QRectF(QPointF((width() - fits.width()) / 2, (height() - fits.height()) / 2), fits), m_pixmap, m_pixmap.rect());
	}

private:
	QPixmap m_pixmap;
	QIcon m_icon;
};

Quick::Quick(QWidget *parent)
	: QWidget(parent, Qt::Dialog), m_what(new QStackedWidget), m_picture(new Picture), m_text(new QPlainTextEdit), m_name(Look::label({}, Look::Heading)),
	  m_facts(Look::label({}, Look::Note)), m_number(Look::label({}, Look::Note)), m_previous(new QToolButton), m_next(new QToolButton), m_open(new QPushButton(QStringLiteral("Open")))
{
	m_text->setReadOnly(true);
	m_text->setFrameShape(QFrame::NoFrame);
	m_text->document()->setDocumentMargin(AIR);
	m_text->setFont(Look::font(Look::Fixed));
	m_text->setAccessibleName(QStringLiteral("What is in the file"));
	m_what->addWidget(m_picture);
	m_what->addWidget(m_text);

	for (QLabel *l : {m_name, m_facts, m_number})
		l->setWordWrap(false);
	for (QLabel *l : {m_name, m_facts})
		l->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Preferred);
	const struct {
		QToolButton *button;
		const char *icon, *name;
		int by;
	} turns[] = {{m_previous, "go-previous", "Previous page", -1}, {m_next, "go-next", "Next page", 1}};
	for (const auto &t : turns) {
		t.button->setIcon(QIcon::fromTheme(QString::fromLatin1(t.icon)));
		t.button->setToolTip(QString::fromLatin1(t.name));
		t.button->setAccessibleName(t.button->toolTip());
		t.button->setAutoRaise(true);
		connect(t.button, &QToolButton::clicked, this, [this, by = t.by] {
			turn(by);
		});
	}
	connect(m_open, &QPushButton::clicked, this, [this] {
		const KFileItem item = m_item;
		hide();
		Q_EMIT opened(item);
	});

	auto *words = Look::column(2);
	words->addWidget(m_name);
	words->addWidget(m_facts);
	auto *below = Look::row(8);
	below->setContentsMargins(16, 10, 12, 12);
	below->addLayout(words, 1);
	below->addWidget(m_previous);
	below->addWidget(m_number);
	below->addWidget(m_next);
	below->addWidget(m_open);
	auto *all = Look::column(0);
	all->addWidget(m_what, 1);
	all->addWidget(new Line);
	all->addLayout(below);
	setLayout(all);

	// Every key means the same, wherever the focus is
	for (QWidget *w : {static_cast<QWidget *>(this), static_cast<QWidget *>(m_text), static_cast<QWidget *>(m_open), static_cast<QWidget *>(m_previous), static_cast<QWidget *>(m_next)})
		w->installEventFilter(this);
	for (QWidget *w : {static_cast<QWidget *>(m_previous), static_cast<QWidget *>(m_next), static_cast<QWidget *>(m_open)})
		w->setFocusPolicy(Qt::NoFocus);
	setFocusPolicy(Qt::StrongFocus);

	connect(&Previews::self(), &Previews::ready, this, [this](const QUrl &url) {
		if (isVisible() && url == m_item.url())
			draw();
	});
	connect(&m_reading, &QFutureWatcher<QString>::finished, this, &Quick::read);

	const QSize room = parent->screen()->availableSize();
	setMinimumSize(360, 260);
	resize(QSize(960, 720).boundedTo(room * .8));
}

KFileItem Quick::item() const
{
	return m_item;
}

int Quick::page() const
{
	return m_page;
}

void Quick::look(const KFileItem &item)
{
	if (item.isNull())
		return;
	const bool same = isVisible() && item.url() == m_item.url() && item.time(KFileItem::ModificationTime) == m_item.time(KFileItem::ModificationTime) && item.size() == m_item.size();
	if (same)
		return;
	m_item = item;
	m_page = m_pages = 0;
	const QString name = Look::plain(item.text());
	setWindowTitle(name);
	m_name->setText(name);
	m_name->setToolTip(name);
	m_text->clear();
	m_what->setCurrentWidget(m_picture);
	m_picture->set({}, FolderModel::icon(item));
	m_reading.cancel();
	bool local = false;
	const QString path = item.mostLocalUrl(&local).toLocalFile();
	if (!Previews::can(item) && local && item.isRegularFile() && !item.isSlow())
		m_reading.setFuture(QtConcurrent::run(&Facts::text, path));
	show();
	draw();
}

/** Show the picture if it is there, and ask for it if not. */
void Quick::draw()
{
	const int longer = qCeil(std::max(m_picture->width(), m_picture->height()) * devicePixelRatio());
	const int size = std::min(PICTURE_LARGEST, (longer + STEPS - 1) / STEPS * STEPS);
	const QPixmap pixmap = Previews::self().get(m_item, size, m_page);
	QSize full;
	if (const auto *found = Previews::self().find(m_item, size, m_page)) {
		m_pages = found->pages;
		full = found->full;
	}
	if (!pixmap.isNull() || Previews::self().failed(m_item, size, m_page))
		m_picture->set(pixmap, FolderModel::icon(m_item));	// until then the page before stays
	QStringList facts = {m_item.mimeComment()};
	if (!full.isEmpty())
		facts += QStringLiteral("%1 × %2").arg(full.width()).arg(full.height());
	if (!m_item.isDir())
		facts += Look::size(qint64(m_item.size()));
	facts += Look::moment(m_item.time(KFileItem::ModificationTime));
	facts.removeAll(QString());
	m_facts->setText(facts.join(QStringLiteral("  ·  ")));
	for (QWidget *w : {static_cast<QWidget *>(m_previous), static_cast<QWidget *>(m_number), static_cast<QWidget *>(m_next)})
		w->setVisible(m_pages > 1);
	m_number->setText(QStringLiteral("%1 of %2").arg(m_page + 1).arg(m_pages));
	m_previous->setEnabled(m_page > 0);
	m_next->setEnabled(m_page + 1 < m_pages);
}

void Quick::turn(int by)
{
	const int page = std::clamp(m_page + by, 0, std::max(0, m_pages - 1));
	if (page == m_page)
		return;
	m_page = page;
	draw();
}

/** The text arrived. */
void Quick::read()
{
	if (m_reading.isCanceled() || !m_reading.future().resultCount())
		return;
	const QString text = m_reading.result();
	if (text.isEmpty())
		return;
	m_text->setPlainText(text);
	m_what->setCurrentWidget(m_text);
}

bool Quick::press(QKeyEvent *event)
{
	const bool plain = !(event->modifiers() & ~Qt::KeypadModifier);
	if (!plain)
		return false;
	switch (event->key()) {
	case Qt::Key_Space:
	case Qt::Key_Escape:
		if (!event->isAutoRepeat())
			hide();
		return true;
	case Qt::Key_Return:
	case Qt::Key_Enter:
		m_open->click();
		return true;
	case Qt::Key_Left:
	case Qt::Key_Right:
	case Qt::Key_Up:
	case Qt::Key_Down:
		Q_EMIT moved(event);
		return true;
	case Qt::Key_PageUp:
	case Qt::Key_PageDown:
		if (m_what->currentWidget() == m_text)
			return false;
		turn(event->key() == Qt::Key_PageUp ? -1 : 1);
		return true;
	default:
		return false;
	}
}

bool Quick::eventFilter(QObject *watched, QEvent *event)
{
	if (event->type() == QEvent::KeyPress)
		return press(static_cast<QKeyEvent *>(event));
	return QWidget::eventFilter(watched, event);
}

void Quick::resizeEvent(QResizeEvent *event)
{
	QWidget::resizeEvent(event);
	if (isVisible())
		draw();
}

void Quick::hideEvent(QHideEvent *event)
{
	QWidget::hideEvent(event);
	m_reading.cancel();
}
