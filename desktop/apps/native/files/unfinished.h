/* Files whose copy was cut off: the computer lost power, the disk was pulled out, or the file manager was stopped. */
#pragma once
#include <QUrl>

namespace KIO
{
class CopyJob;
}

/** KDE writes a copy under its real name from the first byte, so half a film looks like a whole one. The file that
    is being written is noted in ~/.config/valcon/files.conf until it is complete. */
namespace Unfinished
{
void watch(KIO::CopyJob *job);
/** The files in this folder that were never completed, by name. Files that are gone or whole are forgotten. */
QStringList in(const QUrl &folder);

/** What watch() does for one file. began() says which file gets the bytes. */
QString began(const QUrl &from, const QUrl &to);
enum class End { Well, Failed, Next };	// Next: another file has begun, and nobody said how this one went
void ended(const QString &path, End how);
/** For tests: as after a new start. */
void forTests();
}
