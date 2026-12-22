/* Search for text in all files of a folder. */
#pragma once
#include <KTextEditor/Range>
#include <QFutureWatcher>
#include <QRegularExpression>
#include <QTimer>
#include <QWidget>

class QLabel;
class QLineEdit;
class QToolButton;
class QTreeWidget;
class QTreeWidgetItem;

/** One place in a file. text is the line around it, and from where the hit begins in it. */
struct Hit {
	KTextEditor::Range range;
	QString text;
	int from = 0;
};

struct Found {
	QString path;
	QList<Hit> hits;
};

class Search : public QWidget
{
	Q_OBJECT
public:
	explicit Search(QWidget *parent = nullptr);
	~Search() override;
	void setFolder(const QString &folder);
	/** Go to the field, and search for this text if there is one. */
	void start(const QString &text = {});
	QLineEdit *field() const;
	QTreeWidget *results() const;
	bool isBusy() const;

	/** All hits in a file. Files that hold no text have none. */
	static Found look(const QString &path, const QRegularExpression &what);

Q_SIGNALS:
	void chosen(const QString &path, KTextEditor::Range range);

private:
	void search();
	void add(const Found &found);
	void say();
	void open(QTreeWidgetItem *item);

	QLineEdit *m_field;
	QToolButton *m_case, *m_words, *m_pattern;
	QLabel *m_note;
	QTreeWidget *m_results;
	QString m_folder;
	QRegularExpression m_what;
	QTimer m_soon;
	QFutureWatcher<QStringList> m_walk;
	QFutureWatcher<Found> m_look;
	int m_hits = 0, m_files = 0, m_next = 0;
	bool m_full = false, m_busy = false;
};
