/* Small pictures of files. */
#pragma once
#include <KFileItem>
#include <QCache>
#include <QObject>
#include <QPixmap>
#include <QSet>
#include <QUrl>

/** Keeps the pictures, and asks valcon-picture for new ones. They are never written to the disk,
 * because they would show there what is in a file even after that is deleted or encrypted. */
class Previews : public QObject
{
	Q_OBJECT
public:
	struct Picture {
		QPixmap pixmap;
		QSize full;	// of what is in the file, in points
		int pages = 0;
	};

	static Previews &self();
	~Previews() override;

	/** Whether there can be a picture of such a file. */
	static bool can(const KFileItem &item);
	/** The picture, if it is there. If not, ready() follows once it is. */
	QPixmap get(const KFileItem &item, int size, int page = 0);
	const Picture *find(const KFileItem &item, int size, int page = 0) const;
	/** Whether the file was tried, and has no picture. */
	bool failed(const KFileItem &item, int size, int page = 0) const;
	/** Drop all wishes that nobody has begun with. */
	void forget();

	/** Where the program is. */
	static QString program;
	/** The command that runs it in its sandbox. Empty without bubblewrap. */
	static QStringList sandbox(const QString &program);
	int running() const;

Q_SIGNALS:
	void ready(const QUrl &url);

private:
	class Helper;
	struct Wish {
		QUrl url;
		QString key, path;
		int size, page;
		bool film;
	};

	Previews();
	static QString key(const KFileItem &item, int size, int page);
	void next();
	void take(Helper *helper, const Wish &wish, const Picture &picture);
	void lost(Helper *helper);

	QCache<QString, Picture> m_pictures;
	QSet<QString> m_none, m_waiting;
	QList<Wish> m_wishes;	// the newest last, and those come first
	QList<Helper *> m_helpers;
	int m_misses = 0;	// helpers in a row that ended without an answer
};
