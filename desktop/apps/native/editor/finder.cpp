#include "finder.h"

#include "look.h"
#include "walk.h"

#include <KFuzzyMatcher>
#include <QAbstractItemView>
#include <QBoxLayout>
#include <QDir>
#include <QFileInfo>
#include <QKeyEvent>
#include <QLineEdit>
#include <QListView>
#include <QPainter>
#include <QStandardItemModel>
#include <QStyledItemDelegate>
#include <QtConcurrentRun>

static const int SHOWN = 40;
enum { PathRole = Qt::UserRole, FolderRole };

/** The name of the file, and its folder after it in a quieter color. */
class Offer : public QStyledItemDelegate
{
public:
	using QStyledItemDelegate::QStyledItemDelegate;

	void paint(QPainter *painter, const QStyleOptionViewItem &option, const QModelIndex &index) const override
	{
		QStyledItemDelegate::paint(painter, option, index);
		QStyleOptionViewItem o = option;
		initStyleOption(&o, index);
		const QStyle *style = o.widget->style();
		const QRect text = style->subElementRect(QStyle::SE_ItemViewItemText, &o, o.widget);
		const int gap = o.fontMetrics.horizontalAdvance(o.text) + 14;
		const QRect rest = text.adjusted(gap, 0, -4, 0);
		if (rest.width() < 20)
			return;
		painter->save();
		painter->setFont(Look::font(Look::Note));
		painter->setPen(o.palette.color(QPalette::PlaceholderText));
		painter->drawText(rest, Qt::AlignVCenter | Qt::AlignLeft, painter->fontMetrics().elidedText(index.data(FolderRole).toString(), Qt::ElideMiddle, rest.width()));
		painter->restore();
	}
};

Finder::Finder(QWidget *parent)
	: QFrame(parent), m_field(new QLineEdit), m_list(new QListView), m_note(Look::label({}, Look::Note)), m_model(new QStandardItemModel(this))
{
	m_field->setClearButtonEnabled(true);
	m_field->installEventFilter(this);
	m_list->setModel(m_model);
	m_list->setItemDelegate(new Offer(this));
	m_list->setEditTriggers(QAbstractItemView::NoEditTriggers);
	m_list->setFrameShape(QFrame::NoFrame);
	m_list->setFocusPolicy(Qt::NoFocus);
	m_list->setUniformItemSizes(true);
	m_list->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
	auto *layout = Look::column(6);
	layout->setContentsMargins(8, 8, 8, 8);
	layout->addWidget(m_field);
	layout->addWidget(m_list, 1);
	layout->addWidget(m_note);
	setLayout(layout);
	m_list->viewport()->setAutoFillBackground(false);
	parent->installEventFilter(this);
	connect(m_field, &QLineEdit::textEdited, this, &Finder::match);
	connect(m_list, &QListView::clicked, this, &Finder::choose);
	connect(&m_walk, &QFutureWatcher<QStringList>::finished, this, [this] {
		if (m_walk.isCanceled() || !m_walk.future().resultCount())
			return;
		m_files = m_walk.result();
		match();
	});
	hide();
}

Finder::~Finder()
{
	m_walk.cancel();
}

QLineEdit *Finder::field() const
{
	return m_field;
}

QStringList Finder::offers() const
{
	QStringList all;
	for (int r = 0; r < m_model->rowCount(); ++r)
		all += m_model->index(r, 0).data(PathRole).toString();
	return all;
}

void Finder::start(const QString &folder, const QStringList &recent)
{
	if (folder != m_folder)
		m_files.clear();
	m_folder = folder;
	m_recent = recent;
	m_walk.cancel();
	if (!folder.isEmpty())
		m_walk.setFuture(QtConcurrent::run(Walk::files, folder));
	m_field->clear();
	m_field->setPlaceholderText(folder.isEmpty() ? QStringLiteral("A recent file, or name:12 for a line") : QStringLiteral("A part of a file's name, or name:12 for a line"));
	match();
	show();
	raise();
	m_field->setFocus();
}

void Finder::place()
{
	const int rows = std::max(1, m_model->rowCount()), row = std::max(m_list->sizeHintForRow(0), fontMetrics().height() + 6);
	m_list->setVisible(m_model->rowCount());
	const int width = std::min(620, parentWidget()->width() - 24);
	const int around = m_field->sizeHint().height() + (m_note->isHidden() ? 0 : m_note->sizeHint().height() + 6) + 16 + (m_model->rowCount() ? 6 : 0);
	setGeometry((parentWidget()->width() - width) / 2, 44, width, std::min({around + (m_model->rowCount() ? rows * row + 4 : 0), 420, parentWidget()->height() - 60}));
}

void Finder::match()
{
	QString text = m_field->text().trimmed();
	m_line = 0;
	if (const qsizetype colon = text.lastIndexOf(QLatin1Char(':')); colon >= 0) {
		bool number = false;
		const int line = QStringView(text).sliced(colon + 1).toInt(&number);
		if (number || colon == text.size() - 1) {
			m_line = std::max(0, line);
			text.truncate(colon);
		}
	}
	struct Hit {
		int score;
		QString path;
	};
	QList<Hit> hits;
	if (text.isEmpty()) {
		for (const QString &path : std::as_const(m_recent))
			hits += {0, path};
	} else {
		text.remove(QLatin1Char(' '));
		const auto look = [&](const QString &path, const QString &full) {
			const KFuzzyMatcher::Result whole = KFuzzyMatcher::match(text, path);
			if (!whole.matched)
				return;
			// A hit in the name itself counts more than one in its folder
			const KFuzzyMatcher::Result name = KFuzzyMatcher::match(text, QStringView(path).sliced(path.lastIndexOf(QLatin1Char('/')) + 1));
			hits += {name.matched ? name.score + 1000 : whole.score, full};
		};
		for (const QString &path : std::as_const(m_files))
			look(path, m_folder + QLatin1Char('/') + path);
		if (m_folder.isEmpty()) {
			for (const QString &path : std::as_const(m_recent))
				look(path, path);
		}
		const auto better = [](const Hit &a, const Hit &b) {
			return a.score != b.score ? a.score > b.score : a.path.size() < b.path.size();
		};
		if (hits.size() > SHOWN) {
			std::partial_sort(hits.begin(), hits.begin() + SHOWN, hits.end(), better);
			hits.resize(SHOWN);
		} else {
			std::stable_sort(hits.begin(), hits.end(), better);
		}
	}

	m_model->clear();
	const QString inside = m_folder + QLatin1Char('/'), home = QDir::homePath() + QLatin1Char('/');
	for (const Hit &hit : std::as_const(hits)) {
		const QFileInfo info(hit.path);
		QString folder = info.path() + QLatin1Char('/');
		if (!m_folder.isEmpty() && folder.startsWith(inside))
			folder.remove(0, inside.size());
		else if (folder.startsWith(home))
			folder.replace(0, home.size(), QStringLiteral("~/"));
		auto *item = new QStandardItem(Look::plain(info.fileName()));
		item->setData(hit.path, PathRole);
		item->setData(Look::plain(folder), FolderRole);
		m_model->appendRow(item);
	}
	m_list->setCurrentIndex(m_model->index(0, 0));
	const bool walking = m_files.isEmpty() && !m_folder.isEmpty() && m_walk.isRunning();
	m_note->setText(walking ? QStringLiteral("Looking through the folder …") : hits.isEmpty() && !text.isEmpty() ? QStringLiteral("No file has a name like this.") : m_files.size() >= Walk::MOST ? QStringLiteral("The folder has too many files. Only the first %L1 are searched.").arg(Walk::MOST) : QString());
	m_note->setVisible(!m_note->text().isEmpty());
	place();
}

void Finder::choose()
{
	const QString path = m_list->currentIndex().data(PathRole).toString();
	const bool here = m_line > 0 && m_field->text().trimmed().startsWith(QLatin1Char(':'));	// a line of the text that is open
	if (path.isEmpty() && !here)
		return;
	hide();
	Q_EMIT chosen(here ? QString() : path, m_line);
}

bool Finder::eventFilter(QObject *watched, QEvent *event)
{
	if (watched != m_field) {
		if (event->type() == QEvent::Resize && isVisible())
			place();
		return QFrame::eventFilter(watched, event);
	}
	if (event->type() == QEvent::FocusOut && isVisible() && static_cast<QFocusEvent *>(event)->reason() != Qt::PopupFocusReason && static_cast<QFocusEvent *>(event)->reason() != Qt::ActiveWindowFocusReason) {
		hide();
		Q_EMIT closed();
	} else if (event->type() == QEvent::KeyPress) {
		const auto *key = static_cast<QKeyEvent *>(event);
		const int row = m_list->currentIndex().row(), rows = m_model->rowCount();
		switch (key->key()) {
		case Qt::Key_Escape:
			hide();
			Q_EMIT closed();
			return true;
		case Qt::Key_Return:
		case Qt::Key_Enter:
			choose();
			return true;
		case Qt::Key_Down:
		case Qt::Key_Up:
			if (rows)
				m_list->setCurrentIndex(m_model->index((row + (key->key() == Qt::Key_Down ? 1 : rows - 1)) % rows, 0));
			return true;
		}
	}
	return QFrame::eventFilter(watched, event);
}

void Finder::paintEvent(QPaintEvent *)
{
	QPainter p(this);
	p.setRenderHint(QPainter::Antialiasing);
	p.setPen(Look::over(.24));
	p.setBrush(palette().window());
	p.drawRoundedRect(QRectF(rect()).adjusted(.5, .5, -.5, -.5), 14, 14);
}
