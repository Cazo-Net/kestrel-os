/* Folders that other computers share. */
#pragma once
#include <QUrl>

namespace Network
{
/** What someone typed to reach one: \\computer\folder as in Windows, computer/folder, or an address such as sftp://computer. */
QUrl address(const QString &typed);
/** The address with the user name that opened this computer before. Without it KDE looks for the password
    under the name that the user has on this computer, does not find it and asks again. */
QUrl withName(const QUrl &url);
void rememberName(const QUrl &url);
/** All computers that share folders, or everything that is not on this computer. */
bool isOverview(const QUrl &url);
}
