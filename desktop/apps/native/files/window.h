/* A window with folders. */
#pragma once
#include "pane.h"

#include <KFileItem>
#include <KIO/AskUserActionInterface>
#include <QMainWindow>
#include <QPointer>
#include <QSplitter>

class Details;
class KFileItemActions;
class KFilePlacesModel;
class PlacesModel;
class KNewFileMenu;
class KUrlNavigator;
class Places;
class Quick;
class QActionGroup;
class QDropEvent;
class QLabel;
class QMenu;
class QSlider;
class QTabBar;
class QToolButton;
class Terminal;

/** One tab: a folder, or two side by side. */
class Tab : public QSplitter
{
	Q_OBJECT
public:
	explicit Tab(KFilePlacesModel *places, QWidget *parent = nullptr);
	Pane *pane() const;	// the one that the user works in
	Pane *other() const;
	QList<Pane *> panes() const;
	Pane *add();
	void removeOther();
	void setActive(Pane *pane);

private:
	KFilePlacesModel *const m_places;
	QPointer<Pane> m_active;
};

class Window : public QMainWindow
{
	Q_OBJECT
public:
	explicit Window(const QUrl &url, const QList<QUrl> &choose = {});
	~Window() override;

	static QList<Window *> all();
	/** "Undo" waits for this job, the last thing that the user did. */
	static void latest(KJob *job);
	Pane *pane() const;
	Tab *tab() const;
	int tabs() const;
	Details *details() const;
	Terminal *terminal() const;
	Places *places() const;
	QAction *action(const QString &name) const;
	/** The window that the space bar opens, or null as long as nobody asked for it. */
	Quick *quickLook() const;

	Tab *openTab(const QUrl &url, bool show = true);
	void closeTab(int index);
	/** Go there in the active folder. A file is chosen in its folder. */
	void go(const QUrl &url);
	void open(const KFileItemList &items);
	/** The same, however many they are. */
	void openAll(const KFileItemList &items);
	/** Come to the front. */
	void raiseHere();
	/** The menu for the chosen files, or for the folder. The caller owns it. */
	QMenu *menu(bool onFile);

protected:
	bool event(QEvent *event) override;
	void resizeEvent(QResizeEvent *event) override;
	void closeEvent(QCloseEvent *event) override;

private:
	void buildActions();
	void buildBars();
	void buildMenu();
	QAction *add(const QString &name, const QString &text, const QString &icon, const QList<QKeySequence> &keys, std::function<void()> then, bool files = false);
	void connectPane(Pane *pane);
	void offerChanges(QPointer<Pane> pane);
	void connectFolder();
	void apply(Pane *pane);
	void eachPane(const std::function<void(Pane *)> &then);

	void moved();
	void changed();
	void count();
	void showTab(int index);
	void arrange();
	void arrangeBars();
	void freeSpace();

	void copy(bool cut);
	void paste(const QUrl &folder);
	void drop(QDropEvent *event, const QUrl &folder);
	KJob *erase(const QList<QUrl> &urls, KIO::AskUserActionInterface::DeletionType how);
	void remove(bool forGood);
	void restore();
	void rename();
	void undo();
	void toOther(bool move);
	void properties();
	void quick();
	void analyze(const QStringList &paths);
	void split();
	void showTerminal(bool show);
	void follow();
	void clipboard();
	void sort(int column, Qt::SortOrder order);
	void openHere(const KFileItemList &items);
	KFileItem folderItem() const;
	QList<QUrl> chosenUrls() const;
	QString summary() const;

	PlacesModel *m_model;
	KFileItemActions *m_with;
	KNewFileMenu *m_new;
	KUrlNavigator *m_address;
	QStackedWidget *m_where, *m_fields;	// the address, or the name of the first page, and the fields for searching
	QWidget *m_commands;
	QToolButton *m_here;
	QList<QToolButton *> m_named, m_spare;	// buttons with words if there is room, and those that a narrow window has no room for
	QSlider *m_zoom;
	Places *m_places;
	Details *m_details;
	QPointer<Quick> m_quick;
	QTabBar *m_bar;
	QStackedWidget *m_tabs;
	QSplitter *m_across, *m_down;
	QPointer<Terminal> m_terminal;
	QLabel *m_count, *m_free;
	QActionGroup *m_columns;
	QMenu *m_menu;
	QHash<QString, QAction *> m_actions;
	QList<QUrl> m_closed;
	QTimer m_soon;
	QUrl m_measured;
	QString m_ejected;
	QUrl m_keep;	// goes into the list of places once it has opened
	bool m_wantsPlaces, m_wantsDetails, m_atStart = false;
	int m_room = 0;	// that the buttons need with their words
	int m_erasing = 0;	// jobs
	QSet<QUrl> m_leaving;	// files that they work on
};
