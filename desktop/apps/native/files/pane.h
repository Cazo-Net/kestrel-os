/* One folder in the window: its files, and where the user was before. */
#pragma once
#include "model.h"
#include "view.h"

#include <QPointer>
#include <QWidget>

class KJob;
class Notice;
class QLabel;
class QLineEdit;
class QToolButton;
class Start;
class KFilePlacesModel;

class Pane : public QWidget
{
	Q_OBJECT
public:
	explicit Pane(KFilePlacesModel *places, QWidget *parent = nullptr);
	~Pane() override;

	FolderModel *model() const;
	FileView *view() const;
	Notice *notice() const;
	/** The first page, once it was shown. */
	Start *start() const;
	/** Where the user types what to look for. The window has it in its bar. */
	QLineEdit *field() const;

	QUrl url() const;
	/** The folder that new files go to. During a search, that is the one where it began. */
	QUrl folder() const;
	/** A short name for it. */
	QString title() const;
	static QString titleOf(const QUrl &url);
	bool isSearch() const;
	bool isTrash() const;
	/** Whether it shows the first page, and no folder. */
	bool isStart() const;

	void go(const QUrl &url, const QList<QUrl> &choose = {});
	bool canGoBack() const;
	bool canGoForward() const;
	bool canGoUp() const;
	void back();
	void forward();
	void up();
	void reload();

	/** Show the field for searching. */
	void find();
	void endSearch();
	bool isFinding() const;
	/** With two folders side by side, a line shows in which one the user works. */
	void setMark(bool show, bool active);

	/** Choose these files once they are there. */
	void chooseLater(const QList<QUrl> &urls);
	/** A job begins that makes files here. It tells each one with made(). */
	void expect();
	/** Choose this one as well, unless the user chose others since expect(). */
	void made(const QUrl &url);
	void rename(const KFileItem &item, const QString &name);

Q_SIGNALS:
	/** It shows another folder. */
	void moved();
	/** Other files are there or chosen. */
	void changed();
	void busy(bool now);
	/** The first page wants this. */
	void fileAsked(const KFileItem &item);
	void tabAsked(const QUrl &url);
	/** Someone works in here. */
	void touched();

protected:
	bool eventFilter(QObject *watched, QEvent *event) override;
	void resizeEvent(QResizeEvent *event) override;

private:
	struct Stop {
		QUrl url, current;
		int scrolled = 0;
	};

	void leave();
	void show(bool again = false);
	void arrived();
	void tryChoose();
	void searchText();
	void searchBelow();
	void say();
	void lookFurther();
	void name();

	FolderModel *const m_model;
	FileView *const m_view;
	Notice *const m_notice;
	QLabel *const m_empty;
	KFilePlacesModel *const m_places;
	Start *m_start = nullptr;
	QWidget *m_mark, *m_searching;
	QPointer<QLineEdit> m_field;
	QToolButton *m_contents;
	QLabel *m_hint;
	QList<Stop> m_stops;
	int m_at = -1;
	QList<QUrl> m_awaited;
	QSet<QUrl> m_known;	// chosen before those came, or chosen here because they came
	QTimer m_waiting, m_trying, m_slow;
	bool m_arriving = false;
	FileView::Mode m_before = FileView::Tiles;	// the view that a search replaced
};
