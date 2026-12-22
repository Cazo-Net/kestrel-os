/* Characters that nobody sees. Some change the order in which a line is shown, so that code reads differently
 * from what it does. Others hide a message, or a whole program. They get a mark in the text, and a note above it
 * says so. Those that a language or an emoji needs at this place get none. */
#pragma once
#include <KTextEditor/InlineNoteProvider>
#include <QPointer>

namespace KTextEditor
{
class Document;
class Message;
class View;
}

class Hidden : public KTextEditor::InlineNoteProvider
{
	Q_OBJECT
public:
	/** Watches the text for as long as it is open. */
	explicit Hidden(KTextEditor::Document *document);
	/** Show the marks in this view as well. */
	void mark(KTextEditor::View *view);

	/** A character that nobody sees, or a row of the same, and what to show for it. */
	struct Mark {
		int at, length;
		QString name;
	};
	static QList<Mark> marks(QStringView line);
	/** The text in its real order: each hidden character became its name, as in ‹RLO›. */
	static QString plain(const QString &text);

	QList<int> inlineNotes(int line) const override;
	QSize inlineNoteSize(const KTextEditor::InlineNote &note) const override;
	void paintInlineNote(const KTextEditor::InlineNote &note, QPainter &painter, Qt::LayoutDirection direction) const override;

Q_SIGNALS:
	/** Someone wants to read the text in its real order. */
	void plainAsked(KTextEditor::Document *document);

private:
	/** The marks of this line. The last ones are kept, because each of them is asked for several times. */
	const QList<Mark> &marksOf(int line) const;
	QString nameOf(const KTextEditor::InlineNote &note) const;
	void look(int from, int to);
	void warn(int line, int column);

	KTextEditor::Document *const m_document;
	QPointer<KTextEditor::Message> m_note;
	mutable QList<Mark> m_marks;
	mutable int m_line = -1;
	mutable qint64 m_revision = -1;
};
