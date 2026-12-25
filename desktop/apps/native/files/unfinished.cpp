#include "unfinished.h"

#include "settings.h"

#include <KIO/CopyJob>
#include <QFileInfo>
#include <QSet>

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

static QStringList without(const QString &path)
{
	QStringList all = Settings().value(KEY).toStringList();
	all.removeIf([&path](const QString &line) {
		return line.section(TAB, 1) == path;
	});
	return all;
}

void Unfinished::began(const QUrl &from, const QUrl &to)
{
	if (!to.isLocalFile())	// KDE gives those another name until they are complete
		return;
	const QFileInfo original(from.toLocalFile());
	if (from.isLocalFile() && !original.isFile())
		return;
	const QString path = to.toLocalFile();
	s_running.insert(path);
	keep(without(path) << QString::number(from.isLocalFile() ? original.size() : -1) + TAB + path);
}

void Unfinished::ended(const QUrl &to)
{
	const QString path = to.toLocalFile();
	s_running.remove(path);
	if (const QStringList rest = without(path); rest.size() != Settings().value(KEY).toStringList().size())
		keep(rest);
}

void Unfinished::watch(KIO::CopyJob *job)
{
	auto *now = new QUrl;	// the file that is being written
	QObject::connect(job, &KIO::CopyJob::copying, job, [now](KIO::Job *, const QUrl &from, const QUrl &to) {
		if (to == *now)
			return;
		ended(*now);
		*now = to;
		began(from, to);
	});
	QObject::connect(job, &KJob::finished, job, [now] {	// also after "Cancel": KDE removes that half itself
		ended(*now);
		delete now;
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
		const qint64 whole = line.section(TAB, 0, 0).toLongLong();
		if (s_running.contains(file.filePath()))
			continue;
		if (!file.exists() && QFileInfo(file.path()).isDir())	// not while its disk is away
			rest.removeOne(line);
		else if (file.exists() && whole >= 0 && file.size() >= whole)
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
