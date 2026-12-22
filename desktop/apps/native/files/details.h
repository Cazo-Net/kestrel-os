/* The panel that says what is known about the chosen files. */
#pragma once
#include "facts.h"

#include <KFileItem>
#include <QFutureWatcher>
#include <QScrollArea>
#include <QTimer>

class QBoxLayout;
class QGridLayout;
class QLabel;
class QPushButton;

class Details : public QScrollArea
{
	Q_OBJECT
public:
	explicit Details(QWidget *parent = nullptr);

	/** Show these files, or the folder if there are none. The summary says how many there are. */
	void show(const KFileItemList &items, const KFileItem &folder, const QString &summary);
	/** Everything it says, for tests. */
	QString words() const;

Q_SIGNALS:
	void analyze(const QString &path);

protected:
	void changeEvent(QEvent *event) override;

private:
	class Preview;
	void build();
	QLabel *add(const QString &name, const QString &value, QGridLayout *grid);
	void looked();
	void warn(const QStringList &odd);
	void showHash(const QString &path);
	void hashed();

	KFileItemList m_items;
	KFileItem m_folder;
	QString m_summary, m_path;
	QTimer m_soon;
	Preview *m_preview = nullptr;
	QBoxLayout *m_odd = nullptr;
	QGridLayout *m_facts = nullptr;
	QLabel *m_count = nullptr, *m_text = nullptr, *m_sum = nullptr, *m_same = nullptr;
	QPushButton *m_hash = nullptr;
	QFutureWatcher<Facts::Look> m_look;
	QFutureWatcher<QString> m_hashing;
};
