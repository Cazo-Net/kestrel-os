#include "hidden.h"

#include "look.h"

#include <KTextEditor/Document>
#include <KTextEditor/InlineNote>
#include <KTextEditor/Message>
#include <KTextEditor/View>
#include <QAction>
#include <QFontMetricsF>
#include <QPainter>

using KTextEditor::Cursor, KTextEditor::Message;

QString Hidden::name(QStringView text, qsizetype at)
{
	const char16_t c = text[at].unicode();
	if (c < 0xAD)	// nearly all of them
		return {};
	switch (c) {
	case 0x00AD: return QStringLiteral("SHY");	// may break the word here
	case 0x115F:
	case 0x1160:
	case 0x3164:
	case 0xFFA0: return QStringLiteral("FILL");	// letters without a shape
	case 0x200B: return QStringLiteral("ZWSP");
	case 0x2060: return QStringLiteral("WJ");
	case 0xFEFF: return QStringLiteral("BOM");
	case 0x202A: return QStringLiteral("LRE");
	case 0x202B: return QStringLiteral("RLE");
	case 0x202C: return QStringLiteral("PDF");
	case 0x202D: return QStringLiteral("LRO");
	case 0x202E: return QStringLiteral("RLO");
	case 0x2066: return QStringLiteral("LRI");
	case 0x2067: return QStringLiteral("RLI");
	case 0x2068: return QStringLiteral("FSI");
	case 0x2069: return QStringLiteral("PDI");
	}
	// Copies of the ordinary letters that no font shows. The mark tells which one it is
	if (c == 0xDB40 && at + 1 < text.size()) {
		const char32_t tag = QChar::surrogateToUcs4(text[at], text[at + 1]);
		if (tag > 0xE0020 && tag < 0xE007F)
			return QString(QChar(char16_t(tag - 0xE0000)));
		if (tag >= 0xE0000 && tag <= 0xE007F)
			return QStringLiteral("TAG");
	}
	return {};
}

QString Hidden::plain(const QString &text)
{
	QString out;
	out.reserve(text.size());
	for (qsizetype i = 0; i < text.size(); ++i) {
		const QString mark = name(text, i);
		if (mark.isEmpty()) {
			out += text[i];
			continue;
		}
		out += QChar(0x2039) + mark + QChar(0x203A);
		if (text[i].isHighSurrogate())
			++i;
	}
	return out;
}

Hidden::Hidden(KTextEditor::Document *document)
	: m_document(document)
{
	setParent(document);
	connect(document, &KTextEditor::Document::completed, this, &Hidden::look);
	connect(document, &KTextEditor::Document::reloaded, this, &Hidden::look);
	connect(document, &KTextEditor::Document::textInserted, this, [this](KTextEditor::Document *, Cursor at, const QString &text) {
		for (qsizetype i = 0; i < text.size(); ++i) {
			if (!name(text, i).isEmpty()) {
				const QStringView before = QStringView(text).first(i);
				const qsizetype line = before.count(u'\n');
				warn(at.line() + int(line), line ? int(i - before.lastIndexOf(u'\n') - 1) : at.column() + int(i));
				return;
			}
		}
	});
}

void Hidden::mark(KTextEditor::View *view)
{
	view->registerInlineNoteProvider(this);
}

/** The whole text, after it was opened. */
void Hidden::look()
{
	for (int l = 0, lines = m_document->lines(); l < lines; ++l) {
		const QString line = m_document->line(l);
		for (qsizetype i = 0; i < line.size(); ++i) {
			if (line[i].unicode() >= 0xAD && !name(line, i).isEmpty()) {
				warn(l, int(i));
				return;
			}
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
		const QList<KTextEditor::View *> views = m_document->views();
		for (KTextEditor::View *v : views) {
			if (v->isVisible() && (v->hasFocus() || v == views.last())) {
				v->setCursorPosition({line, column});
				v->setFocus();
				return;
			}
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

QList<int> Hidden::inlineNotes(int line) const
{
	QList<int> all;
	const QString text = m_document->line(line);
	for (qsizetype i = 0; i < text.size(); ++i) {
		if (text[i].unicode() >= 0xAD && !name(text, i).isEmpty())
			all += int(i);
	}
	return all;
}

QString Hidden::nameOf(const KTextEditor::InlineNote &note) const
{
	const QString text = m_document->line(note.position().line());
	return note.position().column() < text.size() ? name(text, note.position().column()) : QString();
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
