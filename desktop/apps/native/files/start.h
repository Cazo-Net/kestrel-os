/* The first page: how much room there is, the user's folders, the disks and what was open last. */
#pragma once
#include <KFileItem>
#include <QFutureWatcher>
#include <QPersistentModelIndex>
#include <QScrollArea>
#include <QTimer>
#include <QUrl>
#include <array>

class KFilePlacesModel;
class QBoxLayout;
class QGridLayout;

class Start : public QScrollArea
{
	Q_OBJECT
public:
	explicit Start(KFilePlacesModel *model, QWidget *parent = nullptr);

	/** Its address, which only this window knows. */
	static QUrl url();
	static bool is(const QUrl &url);
	/** Read everything again. */
	void refresh();
	/** Everything it says, for tests. */
	QStringList words() const;

Q_SIGNALS:
	void folderAsked(const QUrl &url, bool inTab);
	void fileAsked(const KFileItem &item);

protected:
	void resizeEvent(QResizeEvent *event) override;
	void focusInEvent(QFocusEvent *event) override;
	void changeEvent(QEvent *event) override;

private:
	class Hero;
	class Tile;
	class Recent;
	struct Space {
		qint64 free = -1, size = -1;
	};
	struct Found {
		QHash<QString, int> counts;	// files in a folder, or -1
		QHash<QString, Space> spaces;
		QList<QUrl> recent;
	};

	static Found look(const QStringList &folders, const QStringList &disks, const QList<QUrl> &recent);
	void build();
	void fill();
	void looked();
	void arrange();

	KFilePlacesModel *const m_model;
	QWidget *m_page;
	Hero *m_hero;
	QGridLayout *m_folders, *m_disks;
	QList<Tile *> m_folderTiles, m_diskTiles;
	QWidget *m_recent;
	QBoxLayout *m_rows;
	QTimer m_soon;
	QFutureWatcher<Found> m_look;
	Found m_found;
	std::array<int, 2> m_columns = {};	// of folders and disks
	QPersistentModelIndex m_opening;	// a disk that is being connected
};
