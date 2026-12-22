/* How other programs ask for a folder: the interface that all desktops have in common. */
#pragma once
#include <QObject>
#include <QUrl>

namespace Files
{
/** Open folders, the first one in a window of its own and the others in its tabs. A file is chosen in its folder. */
void open(const QList<QUrl> &urls);
/** Choose these files in their folders. A window that shows the folder already comes to the front. */
void show(const QList<QUrl> &urls);
}

class FileManager1 : public QObject
{
	Q_OBJECT
	Q_CLASSINFO("D-Bus Interface", "org.freedesktop.FileManager1")
public:
	explicit FileManager1(QObject *parent = nullptr);

public Q_SLOTS:
	Q_SCRIPTABLE void ShowFolders(const QStringList &uris, const QString &startupId);
	Q_SCRIPTABLE void ShowItems(const QStringList &uris, const QString &startupId);
	Q_SCRIPTABLE void ShowItemProperties(const QStringList &uris, const QString &startupId);
};
