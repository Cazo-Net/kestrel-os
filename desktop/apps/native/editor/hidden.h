/* Characters that nobody sees. Some change the order in which a line is shown, so that code reads differently
 * from what it does. Others hide a message. They get a mark in the text, and a note above it says so. */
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

	/** What to show for the character at this place. Empty for one that everybody sees. */
	static QString name(QStringView text, qsizetype at);
	/** The text in its real order: each hidden character became its name, as in ‹RLO›. */
	static QString plain(const QString &text);

	QList<int> inlineNotes(int line) const override;
	QSize inlineNoteSize(const KTextEditor::InlineNote &note) const override;
	void paintInlineNote(const KTextEditor::InlineNote &note, QPainter &painter, Qt::LayoutDirection direction) const override;

Q_SIGNALS:
	/** Someone wants to read the text in its real order. */
	void plainAsked(KTextEditor::Document *document);

private:
	QString nameOf(const KTextEditor::InlineNote &note) const;
	void look();
	void warn(int line, int column);

	KTextEditor::Document *const m_document;
	QPointer<KTextEditor::Message> m_note;
};
