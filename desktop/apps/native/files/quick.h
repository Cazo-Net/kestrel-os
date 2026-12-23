/* A look at a file without opening it: the space bar shows it, and hides it again. */
#pragma once
#include "facts.h"

#include <KFileItem>
#include <QFutureWatcher>
#include <QWidget>

class QLabel;
class QPlainTextEdit;
class QPushButton;
class QStackedWidget;
class QToolButton;

class Quick : public QWidget
{
	Q_OBJECT
public:
	explicit Quick(QWidget *parent);

	/** Show this one. The window stays where it is and keeps its size. */
	void look(const KFileItem &item);
	KFileItem item() const;
	int page() const;

Q_SIGNALS:
	void opened(const KFileItem &item);
	/** An arrow was pressed. The folder decides which file that is. */
	void moved(QKeyEvent *event);

protected:
	bool eventFilter(QObject *watched, QEvent *event) override;
	void resizeEvent(QResizeEvent *event) override;
	void hideEvent(QHideEvent *event) override;

private:
	class Picture;
	bool press(QKeyEvent *event);
	void turn(int by);
	void draw();
	void read();

	KFileItem m_item;
	int m_page = 0, m_pages = 0;
	QStackedWidget *m_what;
	Picture *m_picture;
	QPlainTextEdit *m_text;
	QLabel *m_name, *m_facts, *m_number;
	QToolButton *m_previous, *m_next;
	QPushButton *m_open;
	QFutureWatcher<QString> m_reading;
};
