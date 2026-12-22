/* One side of the window: the tabs, and the text of the one in front. */
#pragma once
#include <QPointer>
#include <QWidget>

class Notice;
class QStackedWidget;
class QTabBar;

namespace KTextEditor
{
class Document;
class View;
}

class Side : public QWidget
{
	Q_OBJECT
public:
	explicit Side(QWidget *parent = nullptr);
	/** The text in front. Null only while there is none. */
	KTextEditor::Document *document() const;
	KTextEditor::View *view() const;
	/** In the order of the tabs. */
	QList<KTextEditor::Document *> documents() const;
	bool holds(KTextEditor::Document *document) const;
	QTabBar *bar() const;
	Notice *notice() const;

	/** Give this text a tab, after the one in front if no place is given. It needs little until someone looks at it. */
	void add(KTextEditor::Document *document, int tab = -1);
	/** Bring it to the front, with a tab if it has none here. */
	KTextEditor::View *show(KTextEditor::Document *document);
	void remove(KTextEditor::Document *document);
	/** What the tab says. modified puts a dot before it. */
	void setTitle(KTextEditor::Document *document, const QString &title, const QString &tip, bool modified);
	/** Go through the tabs. */
	void step(int by);
	/** With two sides, a line shows where the keys go. */
	void setMark(bool several, bool active);

Q_SIGNALS:
	/** Another text is in front. */
	void changed();
	/** Someone works here. */
	void touched();
	void viewMade(KTextEditor::View *view);
	void closeAsked(KTextEditor::Document *document);
	void menuAsked(KTextEditor::Document *document, const QPoint &where);

protected:
	bool eventFilter(QObject *watched, QEvent *event) override;
	void paintEvent(QPaintEvent *event) override;

private:
	KTextEditor::Document *at(int tab) const;
	int find(const KTextEditor::Document *document) const;
	void turn();

	QTabBar *m_bar;
	Notice *m_notice;
	QStackedWidget *m_views;
	QPointer<KTextEditor::Document> m_front;
	bool m_several = false, m_active = true;
};
