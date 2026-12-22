#include "walk.h"

#include <QCollator>
#include <QDirListing>
#include <QPromise>

bool Walk::isSkipped(QStringView folder)
{
	static const QStringView all[] = {u".git", u".hg", u".svn", u"node_modules", u"__pycache__", u".venv", u".tox", u".mypy_cache", u".pytest_cache", u".ruff_cache", u".cache"};
	return std::find(std::begin(all), std::end(all), folder) != std::end(all);
}

static bool below(QPromise<QStringList> &promise, const QString &folder, const QString &from, const QCollator &order, QStringList &found)
{
	QStringList folders, files;
	for (const auto &entry : QDirListing(folder, QDirListing::IteratorFlag::IncludeHidden)) {
		if (promise.isCanceled())
			return false;
		if (entry.isDir()) {
			if (!entry.isSymLink() && !Walk::isSkipped(entry.fileName()))
				folders += entry.fileName();
		} else if (entry.isFile()) {	// not a pipe, which would never end
			files += entry.fileName();
		}
	}
	const auto sorted = [&order](QStringList &names) {
		std::sort(names.begin(), names.end(), [&order](const QString &a, const QString &b) {
			return order.compare(a, b) < 0;
		});
	};
	sorted(folders);
	sorted(files);
	for (const QString &f : std::as_const(folders)) {
		if (!below(promise, folder + QLatin1Char('/') + f, from + f + QLatin1Char('/'), order, found))
			return false;
	}
	for (const QString &f : std::as_const(files)) {
		if (found.size() >= Walk::MOST)
			return false;
		found += from + f;
	}
	return true;
}

void Walk::files(QPromise<QStringList> &promise, const QString &folder)
{
	QCollator order;
	order.setNumericMode(true);
	order.setCaseSensitivity(Qt::CaseInsensitive);
	QStringList found;
	below(promise, folder, {}, order, found);
	promise.addResult(found);
}
