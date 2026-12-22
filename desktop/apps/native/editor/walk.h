/* All files below a folder, for the search and for finding a file by its name. */
#pragma once
#include <QStringList>

template <typename T>
class QPromise;

namespace Walk
{
inline constexpr int MOST = 200'000;
/** Folders that hold copies, not someone's own text. */
bool isSkipped(QStringView folder);
/** The paths, relative to the folder, in the order of the tree. Links to folders are not followed. Runs in a thread. */
void files(QPromise<QStringList> &promise, const QString &folder);
}
