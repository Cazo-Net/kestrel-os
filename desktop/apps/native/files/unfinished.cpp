#include "unfinished.h"

#include "settings.h"

#include <KIO/CopyJob>
#include <QDateTime>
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

/** A note is the size it should reach, what was there when it was noted, and where it is. */
static QString state(const QFileInfo &file)
{
	return file.exists() ? QString::number(file.lastModified().toMSecsSinceEpoch()) + QLatin1Char(':') + QString::number(file.size()) : QStringLiteral("-");
}

static QString where(const QString &line)
{
	return line.section(TAB, 2);
}

/** The file that is not what it should become, or nothing. Over a file that is there, and from another computer, KDE
    writes NAME.part and gives it the name at the end. It makes that file when the first bytes come, so only now is it
    known which of the two got them. A NAME that is as it was at the note is the whole old file, and is never named:
    the button would move a good file to the trash. Its date says nothing, a stick from another time zone is ahead. */
static QString half(const QString &line)
{
	const QString path = where(line), part = path + QStringLiteral(".part");
	if (path.isEmpty())
		return {};
	if (QFileInfo::exists(part))
		return part;
	const QFileInfo file(path);
	const qint64 whole = line.section(TAB, 0, 0).toLongLong();
	const QString before = line.section(TAB, 1, 1);
	if (!file.exists() || before == state(file) || (before != QLatin1String("-") && !before.contains(QLatin1Char(':'))))
		return {};
	return whole < 0 || file.size() < whole ? path : QString();	// without a size to compare with, nobody knows
}

QString Unfinished::began(const QUrl &from, const QUrl &to)
{
	if (!to.isLocalFile())	// KDE gives those another name until they are complete
		return {};
	const QFileInfo original(from.toLocalFile());
	if (from.isLocalFile() && !original.isFile())
		return {};
	const QString path = to.toLocalFile();
	s_running.insert(path);
	QStringList all = Settings().value(KEY).toStringList();
	all.removeIf([&path](const QString &line) {
		return where(line) == path;
	});
	keep(all << QString::number(from.isLocalFile() ? original.size() : -1) + TAB + state(QFileInfo(path)) + TAB + path);
	return path;
}

void Unfinished::ended(const QString &path, End how)
{
	if (!s_running.remove(path))
		return;
	QStringList all = Settings().value(KEY).toStringList();
	// After an error the note stays: a disk that was pulled out comes back with the half on it
	const auto gone = all.removeIf([&path, how](const QString &line) {
		if (where(line) != path)
			return false;
		const bool sized = line.section(TAB, 0, 0).toLongLong() >= 0;
		return how == End::Well || (how == End::Next && !sized) || (sized && QFileInfo::exists(path) && half(line).isEmpty());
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
	QObject::connect(job, &KJob::finished, job, [now, soon](KJob *job) {
		soon->stop();	// a message about the error can keep the job for a while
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
		const QFileInfo noted(where(line));
		if (s_running.contains(noted.filePath()))
			continue;
		const QString file = half(line);
		if (file.isEmpty() && (where(line).isEmpty() || QFileInfo(noted.path()).isDir()))	// not while its disk is away
			rest.removeOne(line);
		else if (!file.isEmpty() && QFileInfo(folder.toLocalFile()) == QFileInfo(noted.path()))
			names << QFileInfo(file).fileName();
	}
	if (rest != all)
		keep(rest);
	return names;
}

void Unfinished::forTests()
{
	s_running.clear();
}
