/* A folder's files on the screen: as pictures or as a table. */
#pragma once
#include <KFileItem>
#include <QPersistentModelIndex>
#include <QStackedWidget>
#include <QUrl>

class FolderModel;
class QAbstractItemView;
class QDropEvent;
class QItemSelectionModel;
class QListView;
class QTreeView;

class FileView : public QStackedWidget
{
	Q_OBJECT
public:
	enum Mode { Tiles, Details };

	explicit FileView(FolderModel *model, QWidget *parent = nullptr);

	Mode mode() const;
	void setMode(Mode mode);
	/** Steps from 0, the smallest. Each mode has its own. */
	int zoom() const;
	int largestZoom() const;
	void setZoom(int step);
	void setZoomOf(Mode mode, int step);
	int zoomOf(Mode mode) const;
	void sort(int column, Qt::SortOrder order);
	/** Show what is in pictures and documents, and not only icons. */
	void setShowPictures(bool show);
	bool showsPictures() const;
	/** A column that says where each file is, for results from several folders. */
	void setShowWhere(bool show);

	QAbstractItemView *view() const;
	QItemSelectionModel *selection() const;
	KFileItemList chosen() const;
	KFileItem current() const;
	/** Choose these files, and show the first one. */
	void choose(const QList<QUrl> &urls);
	/** Choose the next file, or the one before. */
	void step(int by);
	void chooseAll();
	void invert();
	/** Change the current file's name in place. */
	void rename();
	QUrl top() const;
	int scrolled() const;
	void scrollBack(int position);
	/** Where a menu belongs that was asked for with the keyboard. */
	QPoint menuPlace() const;
	bool isTarget(const QModelIndex &index) const;

Q_SIGNALS:
	void opened();
	void tabAsked(const QUrl &url);
	void menuAsked(const QPoint &where, bool onFile);
	void changed();
	void zoomed();
	void sorted(int column, Qt::SortOrder order);
	/** Something was dropped. folder is the one under the pointer, or null for the folder that is shown. */
	void dropped(QDropEvent *event, const KFileItem &folder);
	void back();
	void forward();

protected:
	void resizeEvent(QResizeEvent *event) override;
	void changeEvent(QEvent *event) override;
	bool eventFilter(QObject *watched, QEvent *event) override;

private:
	template<class Base>
	friend class Dropping;
	void layOut();
	void fitColumns();
	void setTarget(const QModelIndex &index);
	bool takes(const QDropEvent *event, const QModelIndex &index) const;
	void press(QMouseEvent *event, const QModelIndex &index);

	FolderModel *const m_model;
	QListView *m_tiles;
	QTreeView *m_table;
	QPersistentModelIndex m_target;
	int m_zoom[2] = {2, 0};
	bool m_pictures = true;
};
