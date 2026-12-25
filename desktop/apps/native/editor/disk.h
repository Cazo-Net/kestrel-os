/* Keeps a text in step with its file when another program writes there. */
#pragma once
#include <QObject>
#include <QTimer>

#include <sys/types.h>
#include <tuple>

namespace KTextEditor
{
class Document;
}

class Disk : public QObject
{
	Q_OBJECT
public:
	explicit Disk(KTextEditor::Document *document);
	/** Look at the file now. Before saving, so that nothing another program wrote is lost without a question. */
	void look();
	/** How many bytes this text needs in its file. */
	static qint64 size(const KTextEditor::Document *document);
	/** Whether the disk of this file has room for so many more bytes. True where the disk doesn't say. */
	static bool room(const QString &path, qint64 bytes);

private:
	using Stamp = std::tuple<ino_t, off_t, time_t, long>;

	void note();
	void again();
	Stamp stamp() const;

	KTextEditor::Document *const m_document;
	Stamp m_known;
	QTimer m_again, m_later;
};
