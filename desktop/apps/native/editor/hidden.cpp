#include "hidden.h"

#include "look.h"

#include <KTextEditor/Document>
#include <KTextEditor/InlineNote>
#include <KTextEditor/Message>
#include <KTextEditor/View>
#include <QAction>
#include <QFontMetricsF>
#include <QPainter>

#include <algorithm>
#include <optional>
#include <utility>

using KTextEditor::Cursor, KTextEditor::Message;

/** Whether Unicode says that nobody sees this character: its property Default_Ignorable_Code_Point. */
static bool isIgnorable(char32_t c)
{
	static const char32_t all[][2] = {{0xAD, 0xAD}, {0x34F, 0x34F}, {0x61C, 0x61C}, {0x115F, 0x1160}, {0x17B4, 0x17B5}, {0x180B, 0x180F}, {0x200B, 0x200F}, {0x202A, 0x202E}, {0x2060, 0x206F},
		{0x3164, 0x3164}, {0xFE00, 0xFE0F}, {0xFEFF, 0xFEFF}, {0xFFA0, 0xFFA0}, {0xFFF0, 0xFFF8}, {0x1BCA0, 0x1BCA3}, {0x1D173, 0x1D17A}, {0xE0000, 0xE0FFF}};
	return std::any_of(std::begin(all), std::end(all), [c](const char32_t (&range)[2]) {
		return c >= range[0] && c <= range[1];
	});
}

/** Whether it picks another look for the character before it, as many emoji need it. */
static bool isSelector(char32_t c)
{
	return (c >= 0xFE00 && c <= 0xFE0F) || (c >= 0xE0100 && c <= 0xE01EF) || (c >= 0x180B && c <= 0x180F && c != 0x180E);
}

/** Whether it has something to do after this one. If not, it only hides. */
static bool isUseful(char32_t c, char32_t before)
{
	if (isSelector(c))	// a second one in a row does nothing, so a row of them holds a message or a program
		return (before >= 0xA9 && !isIgnorable(before)) || (before >= '0' && before <= '9') || before == '#' || before == '*';
	switch (c) {
	case 0x034F:
	case 0x180E:
	case 0x200C:
	case 0x200D:	// they join and part letters that have several shapes, and make one picture out of some emoji
		return before >= 0x300 && (!isIgnorable(before) || isSelector(before));
	}
	return false;
}

static QString shortName(char32_t c)
{
	if (isSelector(c))
		return QStringLiteral("VS");
	// Copies of the ordinary letters that no font shows. The mark tells which one it is
	if (c > 0xE0020 && c < 0xE007F)
		return QString(QChar(char16_t(c - 0xE0000)));
	switch (c) {
	case 0x00AD: return QStringLiteral("SHY");	// may break the word here
	case 0x034F: return QStringLiteral("CGJ");
	case 0x061C: return QStringLiteral("ALM");
	case 0x115F:
	case 0x1160:
	case 0x3164:
	case 0xFFA0: return QStringLiteral("FILL");	// letters without a shape
	case 0x180E: return QStringLiteral("MVS");
	case 0x200B: return QStringLiteral("ZWSP");
	case 0x200C: return QStringLiteral("ZWNJ");
	case 0x200D: return QStringLiteral("ZWJ");
	case 0x200E: return QStringLiteral("LRM");
	case 0x200F: return QStringLiteral("RLM");
	case 0x202A: return QStringLiteral("LRE");
	case 0x202B: return QStringLiteral("RLE");
	case 0x202C: return QStringLiteral("PDF");
	case 0x202D: return QStringLiteral("LRO");
	case 0x202E: return QStringLiteral("RLO");
	case 0x2060: return QStringLiteral("WJ");
	case 0x2066: return QStringLiteral("LRI");
	case 0x2067: return QStringLiteral("RLI");
	case 0x2068: return QStringLiteral("FSI");
	case 0x2069: return QStringLiteral("PDI");
	case 0xFEFF: return QStringLiteral("BOM");
	}
	return c >= 0xE0000 ? QStringLiteral("TAG") : QString::number(uint(c), 16).toUpper();
}

/** Whether it has letters that are read from right to left. */
static bool isFromRight(QStringView line)
{
	return std::any_of(line.begin(), line.end(), [](QChar c) {
		return c.isLetter() && (c.direction() == QChar::DirR || c.direction() == QChar::DirAL);
	});
}

QList<Hidden::Mark> Hidden::marks(QStringView line)
{
	QList<Mark> all;
	QString name;	// of the last one
	int count = 0;	// and how often it stands there
	char32_t last = 0;
	std::optional<bool> fromRight;
	for (qsizetype i = 0, width; i < line.size(); i += width) {
		char32_t c = line[i].unicode();
		width = 1;
		if (line[i].isHighSurrogate() && i + 1 < line.size() && line[i + 1].isLowSurrogate()) {
			c = QChar::surrogateToUcs4(line[i], line[i + 1]);
			width = 2;
		}
		const char32_t before = std::exchange(last, c);
		if (c < 0xAD || !isIgnorable(c) || isUseful(c, before))
			continue;
		if (c == 0x061C || c == 0x200E || c == 0x200F) {	// beside such letters, they put a sign or a number in its place
			if (!fromRight)
				fromRight = isFromRight(line);
			if (*fromRight)
				continue;
		}
		const QString now = shortName(c);
		if (now.size() > 1 && now == name && all.last().at + all.last().length == i) {
			all.last().length += int(width);
			all.last().name = QStringLiteral("%1 ×%2").arg(name).arg(++count);
		} else {
			all += {int(i), int(width), now};
			name = now;
			count = 1;
		}
	}
	return all;
}

QString Hidden::plain(const QString &text)
{
	QString out;
	out.reserve(text.size());
	for (const QStringView line : QStringView(text).split(u'\n')) {
		if (line.data() != text.constData())
			out += u'\n';
		qsizetype done = 0;
		for (const Mark &mark : marks(line)) {
			out += line.sliced(done, mark.at - done);
			out += QChar(0x2039) + mark.name + QChar(0x203A);
			done = mark.at + mark.length;
		}
		out += line.sliced(done);
	}
	return out;
}

Hidden::Hidden(KTextEditor::Document *document)
	: m_document(document)
{
	setParent(document);
	const auto all = [this] {
		look(0, m_document->lines() - 1);
	};
	connect(document, &KTextEditor::Document::completed, this, all);
	connect(document, &KTextEditor::Document::reloaded, this, all);
	connect(document, &KTextEditor::Document::textInserted, this, [this](KTextEditor::Document *, Cursor at, const QString &text) {
		if (!marks(text).isEmpty())	// together with what is around them, they may be useful
			look(at.line(), at.line() + int(text.count(u'\n')));
	});
}

void Hidden::mark(KTextEditor::View *view)
{
	view->registerInlineNoteProvider(this);
}

void Hidden::look(int from, int to)
{
	for (int line = from; line <= to; ++line) {
		if (const QList<Mark> all = marks(m_document->line(line)); !all.isEmpty()) {
			warn(line, all.first().at);
			return;
		}
	}
}

void Hidden::warn(int line, int column)
{
	if (m_note)
		return;
	m_note = new Message(QStringLiteral("Some characters in this text are invisible, or change the order in which it is shown. What you read may not be what a program runs. They have a mark, the first one in line %1.").arg(line + 1), Message::Warning);
	m_note->setWordWrap(true);
	auto *go = new QAction(QStringLiteral("Go there"));
	connect(go, &QAction::triggered, this, [this, line, column] {
		KTextEditor::View *there = nullptr;
		for (KTextEditor::View *v : m_document->views()) {
			if (v->isVisible() && (!there || v->hasFocus()))
				there = v;
		}
		if (there) {
			there->setCursorPosition({line, column});
			there->setFocus();
		}
	});
	m_note->addAction(go, false);
	auto *plain = new QAction(QStringLiteral("Show the real order"));
	connect(plain, &QAction::triggered, this, [this] {
		Q_EMIT plainAsked(m_document);
	});
	m_note->addAction(plain, false);
	m_note->addAction(new QAction(QStringLiteral("Close")));
	m_document->postMessage(m_note);
}

const QList<Hidden::Mark> &Hidden::marksOf(int line) const
{
	if (line != m_line || m_document->revision() != m_revision) {
		m_line = line;
		m_revision = m_document->revision();
		m_marks = marks(m_document->line(line));
	}
	return m_marks;
}

QList<int> Hidden::inlineNotes(int line) const
{
	QList<int> all;
	for (const Mark &mark : marksOf(line))
		all += mark.at;
	return all;
}

QString Hidden::nameOf(const KTextEditor::InlineNote &note) const
{
	const QList<Mark> &all = marksOf(note.position().line());
	const auto it = std::lower_bound(all.begin(), all.end(), note.position().column(), [](const Mark &mark, int column) {
		return mark.at < column;
	});
	return it != all.end() && it->at == note.position().column() ? it->name : QString();
}

static QFont small(QFont font)
{
	font.setPointSizeF(font.pointSizeF() * .75);
	font.setBold(true);
	return font;
}

QSize Hidden::inlineNoteSize(const KTextEditor::InlineNote &note) const
{
	return {int(QFontMetricsF(small(note.font())).horizontalAdvance(nameOf(note))) + 8, note.lineHeight()};
}

void Hidden::paintInlineNote(const KTextEditor::InlineNote &note, QPainter &painter, Qt::LayoutDirection) const
{
	const QRectF box(QPointF(1, 1), QSizeF(inlineNoteSize(note)) - QSizeF(2, 2));
	const QColor color = Look::warning();
	painter.setRenderHint(QPainter::Antialiasing);
	painter.setPen(Qt::NoPen);
	painter.setBrush(color);
	painter.drawRoundedRect(box, 3, 3);
	painter.setFont(small(note.font()));
	painter.setPen(color.lightness() > 128 ? Qt::black : Qt::white);
	painter.drawText(box, Qt::AlignCenter, nameOf(note));
}
