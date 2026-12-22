#include "side.h"

#include "look.h"

#include <KTextEditor/Document>
#include <KTextEditor/View>
#include <QBoxLayout>
#include <QMouseEvent>
#include <QPainter>
#include <QSignalBlocker>
#include <QStackedWidget>
#include <QTabBar>

using KTextEditor::Document, KTextEditor::View;

static const int MARK = 2;

Side::Side(QWidget *parent)
	: QWidget(parent), m_bar(new QTabBar), m_notice(new Notice), m_views(new QStackedWidget)
{
	m_bar->setDocumentMode(true);
	m_bar->setDrawBase(true);
	m_bar->setExpanding(false);
	m_bar->setTabsClosable(true);
	m_bar->setMovable(true);
	m_bar->setElideMode(Qt::ElideMiddle);
	m_bar->setFocusPolicy(Qt::NoFocus);
	m_bar->setContextMenuPolicy(Qt::CustomContextMenu);
	m_bar->setIconSize({8, 8});
	m_bar->installEventFilter(this);
	connect(m_bar, &QTabBar::currentChanged, this, &Side::turn);
	connect(m_bar, &QTabBar::tabCloseRequested, this, [this](int tab) {
		Q_EMIT closeAsked(at(tab));
	});
	connect(m_bar, &QTabBar::tabBarClicked, this, &Side::touched);
	connect(m_bar, &QTabBar::customContextMenuRequested, this, [this](const QPoint &where) {
		if (Document *d = at(m_bar->tabAt(where)))
			Q_EMIT menuAsked(d, m_bar->mapToGlobal(where));
	});
	auto *layout = Look::column(0);
	layout->setContentsMargins(0, MARK, 0, 0);
	layout->addWidget(m_bar);
	layout->addWidget(m_notice);
	layout->addWidget(m_views, 1);
	setLayout(layout);
}

Document *Side::at(int tab) const
{
	return m_bar->tabData(tab).value<Document *>();
}

int Side::find(const Document *document) const
{
	for (int i = 0; i < m_bar->count(); ++i) {
		if (at(i) == document)
			return i;
	}
	return -1;
}

Document *Side::document() const
{
	return at(m_bar->currentIndex());
}

View *Side::view() const
{
	return qobject_cast<View *>(m_views->currentWidget());
}

QList<Document *> Side::documents() const
{
	QList<Document *> all;
	for (int i = 0; i < m_bar->count(); ++i)
		all += at(i);
	return all;
}

bool Side::holds(Document *document) const
{
	return find(document) >= 0;
}

QTabBar *Side::bar() const
{
	return m_bar;
}

Notice *Side::notice() const
{
	return m_notice;
}

void Side::add(Document *document, int tab)
{
	if (holds(document))
		return;
	const QSignalBlocker quiet(m_bar);	// a tab without its text is nothing to show
	tab = m_bar->insertTab(tab < 0 ? m_bar->currentIndex() + 1 : tab, QString());
	m_bar->setTabData(tab, QVariant::fromValue(document));
}

View *Side::show(Document *document)
{
	add(document);
	m_bar->setCurrentIndex(find(document));
	turn();
	return view();
}

/** Show the text of the tab in front. */
void Side::turn()
{
	Document *front = document();
	if (front == m_front)
		return;
	m_front = front;
	if (front) {
		View *view = nullptr;
		for (View *v : front->views()) {
			if (m_views->indexOf(v) >= 0)
				view = v;
		}
		if (!view) {
			view = front->createView(m_views);
			m_views->addWidget(view);
			connect(view, &View::focusIn, this, &Side::touched);
			Q_EMIT viewMade(view);
		}
		m_views->setCurrentWidget(view);
	}
	Q_EMIT changed();
}

void Side::remove(Document *document)
{
	const int tab = find(document);
	if (tab < 0)
		return;
	for (View *v : document->views()) {
		if (m_views->indexOf(v) >= 0) {
			m_views->removeWidget(v);
			delete v;
		}
	}
	m_bar->removeTab(tab);
	turn();
}

static QIcon dot()
{
	static QIcon icon;
	static QRgb color = 0;
	const QColor now = QGuiApplication::palette().color(QPalette::Highlight);
	if (icon.isNull() || color != now.rgb()) {
		color = now.rgb();
		QPixmap picture(32, 32);
		picture.fill(Qt::transparent);
		QPainter p(&picture);
		p.setRenderHint(QPainter::Antialiasing);
		p.setPen(Qt::NoPen);
		p.setBrush(now);
		p.drawEllipse(picture.rect().adjusted(1, 1, -1, -1));
		p.end();
		icon = QIcon(picture);
	}
	return icon;
}

void Side::setTitle(Document *document, const QString &title, const QString &tip, bool modified)
{
	const int tab = find(document);
	if (tab < 0)
		return;
	m_bar->setTabText(tab, QString(title).replace(QLatin1Char('&'), QStringLiteral("&&")));
	m_bar->setTabToolTip(tab, tip.toHtmlEscaped());
	m_bar->setTabIcon(tab, modified ? dot() : QIcon());
}

void Side::step(int by)
{
	const int count = m_bar->count();
	if (count > 1)
		m_bar->setCurrentIndex((m_bar->currentIndex() + by + count) % count);
}

void Side::setMark(bool several, bool active)
{
	if (several == m_several && active == m_active)
		return;
	m_several = several;
	m_active = active;
	update();
}

bool Side::eventFilter(QObject *watched, QEvent *event)
{
	if (event->type() == QEvent::MouseButtonRelease) {
		const auto *mouse = static_cast<QMouseEvent *>(event);
		if (Document *d = at(m_bar->tabAt(mouse->position().toPoint())); d && mouse->button() == Qt::MiddleButton)
			Q_EMIT closeAsked(d);
	}
	return QWidget::eventFilter(watched, event);
}

void Side::paintEvent(QPaintEvent *)
{
	if (m_several && m_active)
		QPainter(this).fillRect(0, 0, width(), MARK, palette().color(QPalette::Highlight));
}
