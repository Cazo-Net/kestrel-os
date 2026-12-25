#include "shelf.h"

#include <KConfigGroup>
#include <KSharedConfig>
#include <KTextEditor/Document>
#include <QCryptographicHash>
#include <QDir>
#include <QSaveFile>
#include <QStandardPaths>
#include <QUuid>

#include <algorithm>
#include <fcntl.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <unistd.h>

using namespace std::chrono_literals;

/** A file that this process locks. The kernel lets go of it when the process ends, however that happens. */
class Run
{
public:
	Run()
		: m_name(QUuid::createUuid().toString(QUuid::Id128))
	{
		m_file = open(path().constData(), O_RDWR | O_CREAT | O_EXCL | O_CLOEXEC | O_NOFOLLOW, 0600);
		if (m_file >= 0)
			flock(m_file, LOCK_EX | LOCK_NB);
	}
	~Run()
	{
		if (m_file >= 0) {
			unlink(path().constData());
			close(m_file);
		}
	}
	QString name() const
	{
		return m_name;
	}
	/** Whether the process that has this name still runs. */
	static bool lives(const QString &name)
	{
		const int file = open(pathOf(name).constData(), O_RDWR | O_CLOEXEC | O_NOFOLLOW);
		if (file < 0)
			return false;
		const bool free = !flock(file, LOCK_EX | LOCK_NB);
		close(file);
		return !free;
	}
	static QByteArray pathOf(const QString &name)
	{
		return QFile::encodeName(Shelf::folder() + QLatin1Char('/') + name + QStringLiteral(".run"));
	}

private:
	QByteArray path() const
	{
		return pathOf(m_name);
	}
	const QString m_name;
	int m_file = -1;
};

static const Run &run()
{
	static const Run one;
	return one;
}

QString Shelf::folder()
{
	return QStandardPaths::writableLocation(QStandardPaths::GenericStateLocation) + QStringLiteral("/valcon/editor");
}

bool Shelf::prepare()
{
	// Here and not in /etc/xdg, because KTextEditor doesn't put the home folder in there for $HOME
	KConfigGroup(KSharedConfig::openConfig(), QStringLiteral("KTextEditor Document")).writeEntry("Swap Directory", folder());
	return QDir().mkpath(folder()) && !chmod(QFile::encodeName(folder()).constData(), 0700);
}

Shelf::Shelf(KTextEditor::Document *document)
	: QObject(document), m_document(document)
{
	static int number = 0;
	m_path = folder() + QStringLiteral("/%1-%2.txt").arg(run().name()).arg(++number);
	m_soon.setSingleShot(true);
	connect(&m_soon, &QTimer::timeout, this, &Shelf::keep);
	connect(document, &KTextEditor::Document::textChanged, this, &Shelf::changed);
	connect(document, &KTextEditor::Document::modifiedChanged, this, &Shelf::changed);
	connect(document, &KTextEditor::Document::documentUrlChanged, this, &Shelf::changed);
}

Shelf::~Shelf()
{
	forget();
}

void Shelf::changed()
{
	if (m_document->isEmpty() || !m_document->isModified() || !isNeeded())
		forget();
	else if (!m_soon.isActive())
		m_soon.start(2s + 1s * (m_document->totalCharacters() / 5'000'000));	// a very long text takes a while to write
}

/** KTextEditor keeps the changes of a file, but only if the file was there when it was opened, is on this computer, and
 * has no very long name. */
bool Shelf::isNeeded() const
{
	const QUrl url = m_document->url();
	if (url.isEmpty())
		return true;
	static const QString mode = QStringLiteral("Swap File Mode");
	return KConfigGroup(KSharedConfig::openConfig(), QStringLiteral("KTextEditor Document")).readEntry(mode, 1)	// someone can turn it off
		&& !(url.isLocalFile() && hasChanges(url.toLocalFile()));
}

bool Shelf::keep()
{
	m_soon.stop();
	if (!isNeeded()) {	// KTextEditor began after the first change
		forget();
		return true;
	}
	QSaveFile file(m_path);
	if (file.open(QIODevice::WriteOnly)) {
		file.setPermissions(QFile::ReadOwner | QFile::WriteOwner);
		file.write(m_document->text().toUtf8());
		if (file.commit())
			return true;
	}
	m_soon.start(10s);	// the disk is full, and there can be room again before the next change
	return false;
}

void Shelf::forget()
{
	m_soon.stop();
	QFile::remove(m_path);
}

QStringList Shelf::left()
{
	QStringList texts;
	const QDir dir(folder());
	for (const QString &name : dir.entryList({QStringLiteral("*-*.txt")}, QDir::Files, QDir::Time | QDir::Reversed)) {
		if (!Run::lives(name.section(QLatin1Char('-'), 0, 0)))
			texts += dir.filePath(name);
	}
	for (const QString &name : dir.entryList({QStringLiteral("*.run")}, QDir::Files)) {
		if (!Run::lives(name.chopped(4)))
			QFile::remove(dir.filePath(name));
	}
	return texts;
}

bool Shelf::hasChanges(const QString &file)
{
	// The name that KTextEditor gives them
	const QByteArray sum = QCryptographicHash::hash(file.toUtf8(), QCryptographicHash::Sha1).toHex();
	return QFileInfo::exists(folder() + QStringLiteral("/%1-%2.kate-swp").arg(QString::fromLatin1(sum), QFileInfo(file).fileName()));
}

bool Shelf::isShared()
{
	const QStringList runs = QDir(folder()).entryList({QStringLiteral("*.run")}, QDir::Files);
	return std::any_of(runs.begin(), runs.end(), [](const QString &name) {
		return name.chopped(4) != run().name() && Run::lives(name.chopped(4));
	});
}
