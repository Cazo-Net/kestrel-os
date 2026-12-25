#include "search.h"

#include "look.h"
#include "walk.h"

#include <QBoxLayout>
#include <QFile>
#include <QHeaderView>
#include <QLineEdit>
#include <QPainter>
#include <QStringDecoder>
#include <QStyledItemDelegate>
#include <QToolButton>
#include <QTreeWidget>
#include <QtConcurrentMap>
#include <QtConcurrentRun>

using namespace std::chrono_literals;

static const int MOST = 5000, MOST_PER_FILE = 1000, SHOWN = 160, BEFORE = 12;
static const qint64 LARGE = 64 << 20;
enum { PathRole = Qt::UserRole, RangeRole, FromRole, LengthRole };

/** A line of a file with the hit marked in it. */
class Excerpt : public QStyledItemDelegate
{
public:
	using QStyledItemDelegate::QStyledItemDelegate;

	void paint(QPainter *painter, const QStyleOptionViewItem &option, const QModelIndex &index) const override
	{
		if (!index.parent().isValid()) {
			QStyledItemDelegate::paint(painter, option, index);
			return;
		}
		QStyleOptionViewItem o = option;
		initStyleOption(&o, index);
		const QString text = std::exchange(o.text, QString());
		const QStyle *style = o.widget->style();
		style->drawControl(QStyle::CE_ItemViewItem, &o, painter, o.widget);
		const QRect area = o.rect.adjusted(4, 0, -4, 0);
		painter->save();
		painter->setClipRect(area);
		painter->setFont(o.font);
		const bool chosen = o.state & QStyle::State_Selected;
		const QFontMetricsF size(o.font);
		const int from = index.data(FromRole).toInt(), length = index.data(LengthRole).toInt();
		const qreal before = size.horizontalAdvance(text.left(from)), hit = size.horizontalAdvance(text.mid(from, length));
		painter->fillRect(QRectF(area.x() + before - 1, area.y() + 2, hit + 2, area.height() - 4), Look::tint(chosen ? .5 : .35, QPalette::Highlight));
		painter->setPen(o.palette.color(QPalette::Text));
		painter->drawText(area, Qt::AlignVCenter | Qt::AlignLeft | Qt::TextSingleLine, text);
		painter->restore();
	}
};

static QToolButton *option(const QString &text, const QString &tip)
{
	auto *b = new QToolButton;
	b->setText(text);
	b->setToolTip(tip);
	b->setAccessibleName(tip);
	b->setCheckable(true);
	b->setAutoRaise(true);
	return b;
}

Search::Search(QWidget *parent)
	: QWidget(parent)
	, m_field(new QLineEdit)
	, m_case(option(QStringLiteral("Aa"), QStringLiteral("Large and small letters differ")))
	, m_words(option(QStringLiteral("|ab|"), QStringLiteral("Whole words only")))
	, m_pattern(option(QStringLiteral(".*"), QStringLiteral("The text is a regular expression")))
	, m_note(Look::label({}, Look::Note))
	, m_results(new QTreeWidget)
{
	m_field->setPlaceholderText(QStringLiteral("Search in all files"));
	m_field->setClearButtonEnabled(true);
	m_results->setHeaderHidden(true);
	m_results->setFrameShape(QFrame::NoFrame);
	m_results->setUniformRowHeights(true);
	m_results->setIndentation(14);
	m_results->setItemDelegate(new Excerpt(this));
	m_results->setTextElideMode(Qt::ElideRight);
	m_results->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
	m_results->setExpandsOnDoubleClick(false);
	m_results->viewport()->setAutoFillBackground(false);
	auto *options = Look::row(2);
	options->addWidget(m_case);
	options->addWidget(m_words);
	options->addWidget(m_pattern);
	options->addStretch(1);
	auto *layout = Look::column(6);
	layout->addWidget(m_field);
	layout->addLayout(options);
	layout->addWidget(m_note);
	layout->addWidget(m_results, 1);
	setLayout(layout);

	m_soon.setSingleShot(true);
	connect(&m_soon, &QTimer::timeout, this, &Search::search);
	connect(m_field, &QLineEdit::textChanged, this, [this](const QString &text) {
		m_soon.start(text.size() > 1 ? 350ms : 0ms);
	});
	connect(m_field, &QLineEdit::returnPressed, this, &Search::search);
	for (QToolButton *b : {m_case, m_words, m_pattern})
		connect(b, &QToolButton::toggled, this, &Search::search);
	connect(m_results, &QTreeWidget::itemClicked, this, &Search::open);
	connect(m_results, &QTreeWidget::itemActivated, this, &Search::open);
	connect(&m_walk, &QFutureWatcher<QStringList>::finished, this, [this] {
		if (m_walk.isCanceled())	// another search began
			return;
		const QString folder = m_folder + QLatin1Char('/');
		const QRegularExpression what = m_what;
		m_look.setFuture(QtConcurrent::mapped(m_walk.result(), [folder, what](const QString &path) {
			return look(folder + path, what);
		}));
		say();
	});
	connect(&m_look, &QFutureWatcher<Found>::resultsReadyAt, this, [this] {
		// In the order of the files, not of who was ready first: the same search shows the same list
		while (!m_full && m_look.future().isResultReadyAt(m_next))
			add(m_look.resultAt(m_next++));
	});
	connect(&m_look, &QFutureWatcher<Found>::finished, this, [this] {
		if (m_look.isCanceled() && !m_full)
			return;
		m_busy = false;
		say();
	});
	say();
}

/** The program would not end before the last file is read. */
Search::~Search()
{
	m_walk.cancel();
	m_look.cancel();
}

void Search::setFolder(const QString &folder)
{
	if (folder == m_folder)
		return;
	m_folder = folder;
	search();
}

void Search::start(const QString &text)
{
	if (!text.isEmpty())
		m_field->setText(text);
	m_field->setFocus();
	m_field->selectAll();
}

QLineEdit *Search::field() const
{
	return m_field;
}

QTreeWidget *Search::results() const
{
	return m_results;
}

bool Search::isBusy() const
{
	return m_busy || m_soon.isActive();
}

void Search::search()
{
	m_soon.stop();
	m_walk.cancel();
	m_look.cancel();
	m_results->clear();
	m_hits = m_files = m_next = 0;
	m_full = m_busy = false;
	const QString text = m_field->text();
	QString pattern = m_pattern->isChecked() ? text : QRegularExpression::escape(text);
	if (m_words->isChecked())
		pattern = QStringLiteral("\\b(?:%1)\\b").arg(pattern);
	QRegularExpression::PatternOptions options = QRegularExpression::MultilineOption;
	if (!m_case->isChecked())
		options |= QRegularExpression::CaseInsensitiveOption | QRegularExpression::UseUnicodePropertiesOption;
	m_what = QRegularExpression(pattern, options);
	if (!text.isEmpty() && m_what.isValid() && !m_folder.isEmpty()) {
		m_busy = true;
		m_walk.setFuture(QtConcurrent::run(Walk::files, m_folder));
	}
	say();
}

Found Search::look(const QString &path, const QRegularExpression &what)
{
	Found found{path, {}};
	QFile file(path);
	if (file.size() > LARGE || !file.open(QIODevice::ReadOnly))
		return found;
	const QByteArray data = file.readAll();
	const auto mark = QStringConverter::encodingForData(data);	// Windows writes some texts in UTF-16, with a mark at the start
	if (!mark && QByteArrayView(data).first(std::min<qsizetype>(data.size(), 8000)).contains('\0'))
		return found;
	QStringDecoder decoder(mark.value_or(QStringDecoder::Utf8));
	QString text = decoder(data);
	if (decoder.hasError() && !mark)
		text = QString::fromLatin1(data);
	// The lines as the editor counts them. And "$" finds no end of a line before a "\r"
	text.replace(QStringLiteral("\r\n"), QStringLiteral("\n")).replace(u'\r', u'\n').replace(QChar(0x2028), u'\n');
	int line = 0;
	qsizetype counted = 0;
	for (auto it = what.globalMatch(text); it.hasNext() && found.hits.size() < MOST_PER_FILE;) {
		const QRegularExpressionMatch m = it.next();
		const qsizetype at = m.capturedStart(), length = m.capturedLength();
		if (!length)
			continue;
		line += int(QStringView(text).sliced(counted, at - counted).count(u'\n'));
		counted = at;
		const qsizetype begin = at ? text.lastIndexOf(u'\n', at - 1) + 1 : 0;
		qsizetype end = text.indexOf(u'\n', at);
		if (end < 0)
			end = text.size();
		Hit hit;
		// A hit over several lines is marked up to the end of the first one
		const qsizetype inLine = std::min(length, end - at);
		hit.range = {line, int(at - begin), line, int(at - begin + inLine)};
		qsizetype first = begin;
		while (first < at && text[first].isSpace())
			++first;
		if (at - first > BEFORE * 2) {	// the list is narrow, and the hit has to be in sight
			first = at - BEFORE;
			hit.text = QChar(0x2026);
		}
		hit.from = int(at - first + hit.text.size());
		hit.text += QStringView(text).sliced(first, std::min<qsizetype>(end - first, SHOWN));
		hit.text.replace(u'\t', u' ');
		found.hits += hit;
	}
	return found;
}

void Search::add(const Found &found)
{
	if (found.hits.isEmpty())
		return;
	++m_files;
	const QString path = found.path.mid(m_folder.size() + 1);
	auto *top = new QTreeWidgetItem({QStringLiteral("%1  %2").arg(Look::plain(path)).arg(found.hits.size())});
	top->setToolTip(0, Look::plain(path).toHtmlEscaped());
	top->setData(0, PathRole, found.path);
	top->setFont(0, Look::font(Look::Strong));
	for (const Hit &hit : found.hits) {
		auto *item = new QTreeWidgetItem(top, {Look::shown(hit.text)});
		item->setData(0, PathRole, found.path);
		item->setData(0, RangeRole, QVariant::fromValue(hit.range));
		item->setData(0, FromRole, hit.from);
		item->setData(0, LengthRole, hit.range.end().column() - hit.range.start().column());
		if (++m_hits >= MOST) {
			m_full = true;
			break;
		}
	}
	m_results->addTopLevelItem(top);
	top->setExpanded(m_files <= 50);
	if (m_full)
		m_look.cancel();
	say();
}

void Search::say()
{
	QString note;
	if (m_folder.isEmpty())
		note = QStringLiteral("Open a folder first.");
	else if (m_field->text().isEmpty())
		note = QStringLiteral("In all files below the open folder.");
	else if (!m_what.isValid())
		note = QStringLiteral("This is not a complete regular expression.");
	else if (m_full)
		note = QStringLiteral("The first %L1 hits. Search for more letters to see fewer.").arg(m_hits);
	else if (m_hits)
		note = QStringLiteral("%L1 %2 in %L3 %4").arg(m_hits).arg(m_hits == 1 ? QStringLiteral("hit") : QStringLiteral("hits")).arg(m_files).arg(m_files == 1 ? QStringLiteral("file") : QStringLiteral("files"));
	else
		note = isBusy() ? QStringLiteral("Searching …") : QStringLiteral("Not in any file.");
	m_note->setText(note);
}

void Search::open(QTreeWidgetItem *item)
{
	if (!item)
		return;
	if (item->childCount())
		item->setExpanded(!item->isExpanded());
	else
		Q_EMIT chosen(item->data(0, PathRole).toString(), item->data(0, RangeRole).value<KTextEditor::Range>());
}
