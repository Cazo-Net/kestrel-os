/* A window with texts. */
#pragma once
#include <KTextEditor/Cursor>
#include <QMainWindow>
#include <QPointer>
#include <QTimer>
#include <QUrl>
#include <functional>

class Finder;
class QMenu;
class QSplitter;
class QStackedWidget;
class QToolButton;
class Search;
class Side;
class Terminal;
class Tree;

namespace KTextEditor
{
class Document;
class View;
}

/** Something to open, and where to go in it. */
struct Target {
	QUrl url;
	KTextEditor::Cursor at = KTextEditor::Cursor::invalid();

	/** From what someone typed in this folder: a path or an address, also with the place in the file that a
	 * compiler or a scanner writes after it, as in name:12:3. */
	static Target from(const QString &text, const QString &here);
	static QList<Target> of(const QList<QUrl> &urls);
};

class Window : public QMainWindow
{
	Q_OBJECT
public:
	Window();
	~Window() override;

	/** The one that was used last comes first. */
	static QList<Window *> all();
	/** Open these in the window that was used last. Without any, open what was open the last time. */
	static Window *openAll(const QList<Target> &targets, bool ownWindow = false);

	QList<Side *> sides() const;
	/** The one where the keys go. */
	Side *side() const;
	KTextEditor::Document *document() const;
	KTextEditor::View *view() const;
	QList<KTextEditor::Document *> documents() const;
	QString folder() const;
	QAction *action(const QString &name) const;
	Finder *finder() const;
	Search *search() const;
	Tree *tree() const;
	Terminal *terminal() const;
	QMenu *menu() const;

	enum How {
		Front,	///< Go there.
		Behind,	///< Only make a tab for it, before the one in front.
		Quietly	///< Don't even make a tab, and don't say or ask anything.
	};
	/** Open this file, if it is not open in some window, or show this folder. Tells the window where it is now.
	 * Null if that is not possible: then this window says why. */
	Window *open(const Target &target, How how = Front);
	/** Open these files, and go to the last one that can be opened. Tells the window where that is. */
	Window *openSome(QList<Target> targets);
	KTextEditor::Document *newText(const QString &text = {});
	/** Empty for none. */
	void setFolder(const QString &folder);
	/** Close it on this side. After the last side, the text goes, if nothing is lost or the user says so. */
	bool close(KTextEditor::Document *document, Side *side);
	using QMainWindow::close;
	/** Close it on all sides without a question. */
	bool discard(KTextEditor::Document *document);
	/** False if it is not saved, whatever the reason. */
	bool save(KTextEditor::Document *document);
	bool saveAs(KTextEditor::Document *document);
	void split();
	/** Write down what is open. */
	void keep();
	/** Open it again. */
	void restore();
	/** Open the texts that the editor kept before it crashed. */
	void recover();
	void raiseHere();

protected:
	void changeEvent(QEvent *event) override;
	void closeEvent(QCloseEvent *event) override;
	void dragEnterEvent(QDragEnterEvent *event) override;
	void dropEvent(QDropEvent *event) override;
	void resizeEvent(QResizeEvent *event) override;

private Q_SLOTS:
	void dropped(QDropEvent *event);

private:
	void buildParts();
	void buildActions();
	void buildBar();
	void fillMenu();
	QAction *add(const char *name, const char *text, const char *icon, const QList<QKeySequence> &keys, std::function<void()> then);

	Side *addSide();
	void leaveSide(Side *side);
	void setActive(Side *side);
	void mark();
	void prepare(KTextEditor::View *view);
	KTextEditor::Document *make();
	KTextEditor::Document *find(const QUrl &url) const;
	static QList<std::pair<Window *, KTextEditor::Document *>> below(const QString &path);
	KTextEditor::Document *blank() const;
	void restoreNext();
	void drop(KTextEditor::Document *document);
	bool write(KTextEditor::Document *document, const QUrl &url);
	bool busy(const QList<KTextEditor::Document *> &documents);
	bool mayClose(const QList<KTextEditor::Document *> &documents);
	void tabMenu(KTextEditor::Document *document, const QPoint &where);
	QString nameOf(const KTextEditor::Document *document) const;
	void titles();
	void front();
	void goTo(KTextEditor::Cursor at);
	void focusText();
	void say(const QString &text);
	void use(const char *name);
	QString askName(const QString &title, const QString &folder, const QString &name = {});

	void askFile();
	void askFolder();
	void newFile(const QString &folder);
	void newFolder(const QString &folder);
	void rename(const QString &path);
	void trash(const QString &path);
	void showPage(int page);
	void showSidebar(int page);
	void showTerminal(bool show);
	void arrange();

	QList<KTextEditor::Document *> m_documents;
	KTextEditor::Document *m_saving = nullptr;
	QPointer<Side> m_side;
	QSplitter *m_sides, *m_across, *m_down;
	QWidget *m_sidebar;
	QStackedWidget *m_page;
	QList<QToolButton *> m_pages;
	Tree *m_tree;
	Search *m_search;
	Finder *m_finder;
	class Field *m_field;
	QPointer<Terminal> m_terminal;
	QMenu *m_menu;
	QHash<QString, QAction *> m_actions;
	QList<Target> m_closed;
	struct Waiting {
		Target target;
		int tab;
	};
	QList<Waiting> m_waiting;
	QTimer m_later, m_keep;
	bool m_wantsSidebar = false;
	bool m_session = false;	// what is open here is what the next start opens
};
