/* The files of the open folder. */
#pragma once
#include <QWidget>

class QFileSystemModel;
class QLabel;
class QMenu;
class QModelIndex;
class QSortFilterProxyModel;
class QTreeView;

class Tree : public QWidget
{
	Q_OBJECT
public:
	explicit Tree(QWidget *parent = nullptr);
	/** Empty for none. */
	void setFolder(const QString &folder);
	QString folder() const;
	/** Choose the file that is open in front, if it is in this folder. */
	void setCurrent(const QString &path);
	QTreeView *view() const;
	QMenu *menu(const QString &path);

Q_SIGNALS:
	void chosen(const QString &path);
	void folderAsked();
	void newFileAsked(const QString &folder);
	void newFolderAsked(const QString &folder);
	void renameAsked(const QString &path);
	void trashAsked(const QString &path);

protected:
	bool eventFilter(QObject *watched, QEvent *event) override;

private:
	QString path(const QModelIndex &index) const;
	void act(const QModelIndex &index);

	QFileSystemModel *m_files;
	QSortFilterProxyModel *m_order;
	QTreeView *m_view;
	QWidget *m_none;
	QString m_folder, m_current;
};
