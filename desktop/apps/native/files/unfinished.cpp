#include "unfinished.h"

#include "settings.h"

#include <KIO/CopyJob>
#include <QFileInfo>
#include <QSet>
#include <QTimer>

#include <chrono>

using namespace std::chrono_literals;

static const QString KEY = QStringLiteral("unfinished");
static const QLatin1Char TAB('\t');
static QSet<QString> s_running;	// what this program is writing now is neither half nor forgotten

static void keep(const QStringList &all)
{
	Settings settings;
	if (all.isEmpty())
		settings.remove(KEY);
	else
		settings.setValue(KEY, all);
	settings.sync();	// it is read after a power cut
}

/** Still not what it should become? Without a size to compare with, nobody knows. */
static bool half(const QString &line)
{
	const QFileInfo file(line.section(TAB, 1));
	const qint64 whole = line.section(TAB, 0, 0).toLongLong();
	return whole < 0 || file.size() < whole;
}

QString Unfinished::began(const QUrl &from, const QUrl &to)
{
	if (!to.isLocalFile())	// KDE gives those another name until they are complete
		return {};
	const QFileInfo original(from.toLocalFile());
	if (from.isLocalFile() && !original.isFile())
		return {};
	// Over a file that is there, KDE writes NAME.part and gives it the name at the end. So the old file stays whole.
	const QString part = to.toLocalFile() + QStringLiteral(".part");
	const QString path = QFileInfo::exists(part) ? part : to.toLocalFile();
	s_running.insert(path);
	QStringList all = Settings().value(KEY).toStringList();
	all.removeIf([&path](const QString &line) {
		return line.section(TAB, 1) == path;
	});
	keep(all << QString::number(from.isLocalFile() ? original.size() : -1) + TAB + path);
	return path;
}

void Unfinished::ended(const QString &path, End how)
{
	if (!s_running.remove(path))
		return;
	QStringList all = Settings().value(KEY).toStringList();
	// After an error the note stays: a disk that was pulled out comes back with the half on it
	const auto gone = all.removeIf([&path, how](const QString &line) {
		if (line.section(TAB, 1) != path)
			return false;
		const bool sized = line.section(TAB, 0, 0).toLongLong() >= 0;
		return how == End::Well || (how == End::Next && !sized) || (sized && QFileInfo::exists(path) && !half(line));
	});
	if (gone)
		keep(all);
}

void Unfinished::watch(KIO::CopyJob *job)
{
	struct Now {
		QUrl from, to;
		QString noted;
	};
	auto now = std::make_shared<Now>();
	// Most files are written in less time than the note takes, and a move on the same disk writes nothing
	auto *soon = new QTimer(job);
	soon->setSingleShot(true);
	soon->setInterval(300ms);
	QObject::connect(soon, &QTimer::timeout, job, [now] {
		now->noted = began(now->from, now->to);
	});
	const auto next = [now, soon](KIO::Job *, const QUrl &from, const QUrl &to) {
		if (to == now->to)
			return;
		ended(std::exchange(now->noted, {}), End::Next);
		now->from = from;
		now->to = to;
		soon->start();
	};
	QObject::connect(job, &KIO::CopyJob::copying, job, next);
	QObject::connect(job, &KIO::CopyJob::moving, job, next);	// to another disk, that is a copy
	QObject::connect(job, &KJob::finished, job, [now](KJob *job) {
		ended(now->noted, job->error() ? End::Failed : End::Well);
	});
}

QStringList Unfinished::in(const QUrl &folder)
{
	QStringList names;
	if (!folder.isLocalFile())
		return names;
	const QStringList all = Settings().value(KEY).toStringList();
	QStringList rest = all;
	for (const QString &line : all) {
		const QFileInfo file(line.section(TAB, 1));
		if (s_running.contains(file.filePath()))
			continue;
		if (!file.exists() ? QFileInfo(file.path()).isDir() : !half(line))	// not while its disk is away
			rest.removeOne(line);
		else if (file.exists() && QFileInfo(folder.toLocalFile()) == QFileInfo(file.path()))
			names << file.fileName();
	}
	if (rest != all)
		keep(rest);
	return names;
}

void Unfinished::forTests()
{
	s_running.clear();
}
