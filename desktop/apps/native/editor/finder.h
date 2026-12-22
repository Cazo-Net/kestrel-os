/* Go to a file by typing a part of its name. */
#pragma once
#include <QFrame>
#include <QFutureWatcher>

class QLabel;
class QLineEdit;
class QListView;
class QStandardItemModel;

class Finder : public QFrame
{
	Q_OBJECT
public:
	explicit Finder(QWidget *parent);
	~Finder() override;
	/** Open with the files below this folder. Without a text, it offers the recent ones. */
	void start(const QString &folder, const QStringList &recent);
	QLineEdit *field() const;
	/** What it offers now, the best first. */
	QStringList offers() const;

Q_SIGNALS:
	/** line counts from 1. 0 if none was typed. */
	void chosen(const QString &path, int line);
	void closed();

protected:
	bool eventFilter(QObject *watched, QEvent *event) override;
	void paintEvent(QPaintEvent *event) override;

private:
	void match();
	void choose();
	void place();

	QLineEdit *m_field;
	QListView *m_list;
	QLabel *m_note;
	QStandardItemModel *m_model;
	QString m_folder;
	QStringList m_files, m_recent;
	QFutureWatcher<QStringList> m_walk;
	int m_line = 0;
};
