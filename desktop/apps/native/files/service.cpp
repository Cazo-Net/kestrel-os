#include "service.h"

#include "window.h"

#include <KIO/Global>
#include <KProtocolManager>
#include <KPropertiesDialog>
#include <KWindowSystem>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDir>
#include <QFileInfo>

static const int MOST = 20;	// a program that asks for more than this is broken, or wants to be a nuisance

namespace Files
{
void open(const QList<QUrl> &urls)
{
	Window *window = nullptr;
	for (const QUrl &url : urls.isEmpty() ? QList<QUrl>({QUrl::fromLocalFile(QDir::homePath())}) : urls.first(std::min<qsizetype>(urls.size(), MOST))) {
		QUrl folder = url;
		QList<QUrl> choose;
		if (url.isLocalFile()) {
			if (const QFileInfo info(url.toLocalFile()); info.exists() && !info.isDir()) {
				folder = KIO::upUrl(url);
				choose = {url};
			}
		}
		if (!window) {
			window = new Window(folder, choose);
			window->raiseHere();
		} else {
			window->openTab(folder, false)->pane()->chooseLater(choose);
		}
	}
}

void show(const QList<QUrl> &urls)
{
	QList<QUrl> folders;
	QHash<QUrl, QList<QUrl>> files;
	for (const QUrl &url : urls) {
		const QUrl folder = KIO::upUrl(url).adjusted(QUrl::StripTrailingSlash);
		if (!files.contains(folder))
			folders += folder;
		files[folder] += url;
	}
	for (const QUrl &folder : folders.first(std::min<qsizetype>(folders.size(), MOST))) {
		Window *there = nullptr;
		for (Window *w : Window::all()) {
			if (w->pane()->url().matches(folder, QUrl::StripTrailingSlash))
				there = w;
		}
		if (there)
			there->pane()->chooseLater(files.value(folder));
		else
			there = new Window(folder, files.value(folder));
		there->raiseHere();
	}
}
}

FileManager1::FileManager1(QObject *parent)
	: QObject(parent)
{
	QDBusConnection bus = QDBusConnection::sessionBus();
	bus.registerObject(QStringLiteral("/org/freedesktop/FileManager1"), this, QDBusConnection::ExportScriptableContents);
	bus.interface()->registerService(QStringLiteral("org.freedesktop.FileManager1"), QDBusConnectionInterface::QueueService);
}

/** Of the addresses that another program sent, those in places that can be shown as a folder. */
static QList<QUrl> urls(const QStringList &uris, const QString &startupId)
{
	if (!startupId.isEmpty())
		KWindowSystem::setCurrentXdgActivationToken(startupId);
	QList<QUrl> all;
	for (const QString &uri : uris) {
		if (const QUrl url(uri); url.isValid() && KProtocolManager::supportsListing(url))
			all += url;
	}
	return all;
}

void FileManager1::ShowFolders(const QStringList &uris, const QString &startupId)
{
	if (const QList<QUrl> all = urls(uris, startupId); !all.isEmpty())
		Files::open(all);
}

void FileManager1::ShowItems(const QStringList &uris, const QString &startupId)
{
	Files::show(urls(uris, startupId));
}

void FileManager1::ShowItemProperties(const QStringList &uris, const QString &startupId)
{
	if (const QList<QUrl> all = urls(uris, startupId); !all.isEmpty())
		KPropertiesDialog::showDialog(all.first(std::min<qsizetype>(all.size(), MOST)));
}
