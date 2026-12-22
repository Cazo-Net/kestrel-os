/* The look that Valcon's apps share. Colors and fonts come from the theme of the desktop, and
 * standard controls keep the theme's own drawing, so nothing here uses a style sheet. */
#pragma once
#include <QFrame>
#include <QLabel>
#include <QPalette>

class QBoxLayout;
class QToolButton;

namespace Look
{
enum Kind { Normal, Title, Heading, Strong, Note, Fixed };

/** Text from outside, such as a file's name. Characters that hide or reorder other ones become a visible mark. */
QString shown(const QString &text);
/** The same on one line, and not longer than limit. */
QString plain(const QString &text, int limit = 300);
QString size(qint64 bytes);
/** A moment in few words: today's time, the day of this year, or the date. */
QString moment(const QDateTime &when);

/** A color of the theme at a low opacity, for lines and hover. */
QColor tint(qreal opacity, QPalette::ColorRole role = QPalette::WindowText);
/** For a warning in the text, readable on dark and on light themes. */
QColor warning();
QFont font(Kind kind);
/** A label that shows text as it is, never as HTML. */
QLabel *label(const QString &text = {}, Kind kind = Normal, bool muted = false);
/** A layout without margins. */
QBoxLayout *row(int gap = 8);
QBoxLayout *column(int gap = 8);
}

/** A thin line between two parts of a window. */
class Line : public QFrame
{
	Q_OBJECT
public:
	explicit Line(Qt::Orientation direction = Qt::Horizontal);

protected:
	void paintEvent(QPaintEvent *event) override;
};

/** A message inside the window. It waits until the user closes it or the reason for it is gone. */
class Notice : public QFrame
{
	Q_OBJECT
public:
	explicit Notice(QWidget *parent = nullptr);
	void say(const QString &text, bool problem = true);
	/** Offer to do something about it. */
	void offer(const QString &text, const QString &action, std::function<void()> then);
	QString text() const;

protected:
	void paintEvent(QPaintEvent *event) override;
	void changeEvent(QEvent *event) override;

private:
	void color();

	QLabel *m_text;
	QToolButton *m_action, *m_close;
	std::function<void()> m_then;
	bool m_problem = true;
};
