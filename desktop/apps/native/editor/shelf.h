/* A text that is not a file yet is kept here every few seconds, so that a crash or a power cut doesn't take it.
 * For most texts that are files, KTextEditor does the same. */
#pragma once
#include <QObject>
#include <QTimer>

namespace KTextEditor
{
class Document;
}

class Shelf : public QObject
{
	Q_OBJECT
public:
	/** Keeps this text until it is saved, empty, or closed. */
	explicit Shelf(KTextEditor::Document *document);
	~Shelf() override;
	/** Write it down now. */
	bool keep();

	/** The texts of a run of the editor that did not end by itself. Who opens one deletes its file. */
	static QStringList left();
	/** Whether KTextEditor keeps changes for this file that were not saved. */
	static bool hasChanges(const QString &file);
	/** Whether the editor runs a second time, for a program that waits for a text. */
	static bool isShared();
	static QString folder();
	/** Make the folder for this and for KTextEditor's own copies. Nobody else can read it. */
	static bool prepare();

private:
	void changed();
	bool isNeeded() const;
	void forget();

	KTextEditor::Document *const m_document;
	QString m_path;
	QTimer m_soon;
};
