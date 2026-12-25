/* The files of one folder, in order. */
#pragma once
#include <KFileItem>
#include <QAbstractTableModel>
#include <QCollator>
#include <QIcon>
#include <QRegularExpression>
#include <QSet>
#include <QTimer>
#include <QUrl>
#include <vector>

class KDirLister;

/** KIO lists the folder and tells what changes in it. This keeps the order, and gives the views what they show. */
class FolderModel : public QAbstractTableModel
{
	Q_OBJECT
public:
	enum Column { Name, Where, Size, Modified, Kind, Columns };
	enum Role { ItemRole = Qt::UserRole, PictureRole, CutRole };
	struct Count {
		int folders = 0, files = 0;
		qint64 bytes = 0;
	};

	/** window is the one that a server's question for a password belongs to. */
	explicit FolderModel(QWidget *window, QObject *parent = nullptr);
	~FolderModel() override;

	void open(const QUrl &url, bool again = false);
	/** Show nothing. */
	void stop();
	QUrl url() const;
	/** The folder itself. Null until it is listed. */
	KFileItem folder() const;
	bool isBusy() const;

	KFileItem item(const QModelIndex &index) const;
	QModelIndex find(const QUrl &url) const;
	/** The rows of those that are here, in order. It looks through the folder only once. */
	QList<int> rows(const QList<QUrl> &urls) const;
	KFileItemList items() const;
	Count count() const;

	/** During a search: a file that was found has another name now, or is not there any more. */
	void renamed(const QUrl &from, const QUrl &to);
	void forgetGone();

	/** Only show names with this text in them, or that match it if it has * or ?. */
	void setFilter(const QString &text);
	QString filter() const;
	void setShowHidden(bool show);
	bool showsHidden() const;
	/** The size of small pictures in pixels, or 0 for none. */
	void setPictures(int pixels);
	/** Files that were cut and wait to be pasted. */
	void setCut(const QSet<QUrl> &urls);

	int sortColumn() const;
	Qt::SortOrder sortOrder() const;
	void sort(int column, Qt::SortOrder order = Qt::AscendingOrder) override;

	int rowCount(const QModelIndex &parent = {}) const override;
	int columnCount(const QModelIndex &parent = {}) const override;
	QVariant data(const QModelIndex &index, int role = Qt::DisplayRole) const override;
	QVariant headerData(int section, Qt::Orientation orientation, int role) const override;
	bool setData(const QModelIndex &index, const QVariant &value, int role = Qt::EditRole) override;
	Qt::ItemFlags flags(const QModelIndex &index) const override;
	QStringList mimeTypes() const override;
	QMimeData *mimeData(const QModelIndexList &indexes) const override;
	Qt::DropActions supportedDragActions() const override;

	static QMimeData *mimeData(const KFileItemList &items);
	/** The name of an icon in the theme. A folder or a starter can name a picture of its own, which would be opened right here. */
	static QString iconName(const KFileItem &item);
	static QIcon icon(const KFileItem &item);

Q_SIGNALS:
	void busy(bool now);
	/** The first look at the folder is complete. */
	void listed();
	void failed(const QString &message);
	/** The server or a link led somewhere else. */
	void redirected(const QUrl &url);
	/** The folder is not there any more. */
	void gone();
	void counted();
	void renameAsked(const KFileItem &item, const QString &name);

private:
	struct Entry {
		KFileItem item;
		QCollatorSortKey key;
		QString name, where;
		qint64 size, time;
		int rank;	// how long ago it was used, among the recent files
		bool folder, hidden;
	};

	Entry make(const KFileItem &item) const;
	bool fits(const KFileItem &item) const;
	bool before(const Entry &a, const Entry &b) const;
	void add(const KFileItemList &items);
	void remove(const KFileItemList &items);
	void change(const QList<QPair<KFileItem, KFileItem>> &items);
	void clear();
	void order();
	int row(const QUrl &url) const;
	void watch();
	void unwatch();
	void compare();

	KDirLister *const m_lister;
	std::vector<Entry> m_entries;
	QCollator m_collator;
	QTimer m_counting, m_quiet;
	QString m_watched;
	QString m_filter;
	QRegularExpression m_wanted;
	QSet<QUrl> m_cut;
	int m_pictures = 0, m_column = Name;
	Qt::SortOrder m_order = Qt::AscendingOrder;
	bool m_busy = false, m_ranked = false;	// recent files have the last one first, until the user asks for another order
};
