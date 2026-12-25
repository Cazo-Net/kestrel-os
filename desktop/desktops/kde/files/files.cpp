// Finds files and folders in the home folder by name, for the launcher and the search bar.
// There is no index and nothing runs in the background: the names are read while somebody searches
// and forgotten seconds later. Hidden folders and the folders of clients stay out.

#include <KApplicationTrader>
#include <KIO/ApplicationLauncherJob>
#include <KIO/JobUiDelegateFactory>
#include <KIO/OpenFileManagerWindowJob>
#include <KIO/OpenUrlJob>
#include <KPluginFactory>
#include <KRunner/AbstractRunner>
#include <KRunner/Action>
#include <KShell>

#include <QDeadlineTimer>
#include <QDir>
#include <QFile>
#include <QMimeDatabase>
#include <QTimer>

#include <algorithm>
#include <chrono>
#include <dirent.h>
#include <fcntl.h>
#include <sys/stat.h>
#include <unistd.h>

using namespace Qt::StringLiterals;
using namespace std::chrono_literals;

namespace
{
constexpr size_t mostNames = 200'000;
constexpr size_t mostFound = 1000;
constexpr size_t mostShown = 12;

// Someone else may be looking at the screen, so clients' names and files never show up here.
const QStringList closed{u"engagements"_s, u"Vaults"_s};
const QStringList noise{u"node_modules"_s, u"__pycache__"_s};

// How well a name fits what was typed: 4 is the name itself, 0 is not at all.
int fit(const QString &name, const QString &typed, const QStringList &words)
{
    if (name.startsWith(typed, Qt::CaseInsensitive)) {
        return name.size() == typed.size() || name[typed.size()] == u'.' ? 4 : 3;
    }
    if (typed.size() < 3) {
        return 0;
    }
    bool begins = true;
    for (const QString &word : words) {
        const qsizetype at = name.indexOf(word, 0, Qt::CaseInsensitive);
        if (at < 0) {
            return 0;
        }
        begins = begins && (at == 0 || !name[at - 1].isLetterOrNumber());
    }
    return begins ? 2 : 1;
}

// A file made by someone else can have line breaks or marks in its name that turn the text around.
QString shown(QString name)
{
    return name.removeIf([](QChar c) {
        switch (c.category()) {
        case QChar::Other_Control:
        case QChar::Separator_Line:
        case QChar::Separator_Paragraph:
            return true;
        case QChar::Other_Format:
            return c.direction() != QChar::DirBN; // not the joiners, which some scripts need
        default:
            return false;
        }
    });
}
}

class Files : public KRunner::AbstractRunner
{
    Q_OBJECT

public:
    Files(QObject *parent, const KPluginMetaData &data)
        : AbstractRunner(parent, data)
    {
        setMinLetterCount(2);
        m_forget.setSingleShot(true);
        m_forget.setInterval(10s);
        connect(&m_forget, &QTimer::timeout, this, [this] {
            m_folders = {};
            m_names = {};
            m_next = 0;
        });
    }

    void match(KRunner::RunnerContext &context) override
    {
        read(context);

        struct Found {
            int fit;
            qint64 changed;
            QString path;
            const Name *name;
        };
        std::vector<Found> found;
        const QString typed = context.query().simplified();
        const QStringList words = typed.split(u' ');
        for (const Name &name : m_names) {
            const int fits = fit(name.text, typed, words);
            if (fits > 0 && found.size() < mostFound) {
                found.push_back({fits, 0, m_folders[name.folder] + u'/' + name.text, &name});
            }
        }
        for (Found &file : found) {
            struct stat status;
            file.changed = lstat(QFile::encodeName(file.path).constData(), &status) == 0 ? status.st_mtime : 0;
        }
        std::sort(found.begin(), found.end(), [](const Found &a, const Found &b) {
            return std::pair(a.fit, a.changed) > std::pair(b.fit, b.changed);
        });
        found.resize(std::min(found.size(), mostShown));

        const QMimeDatabase types;
        QList<KRunner::QueryMatch> matches;
        for (const Found &file : found) {
            const QUrl url = QUrl::fromLocalFile(file.path);
            KRunner::QueryMatch match(this);
            match.setId(url.toString());
            match.setUrls({url});
            match.setText(shown(file.name->text));
            match.setSubtext(shown(KShell::tildeCollapse(m_folders[file.name->folder])));
            match.setIconName(file.name->isFolder ? u"folder"_s : types.mimeTypeForFile(file.path, QMimeDatabase::MatchExtension).iconName());
            match.setActions({KRunner::Action(u"folder"_s, u"document-open-folder"_s, u"Open the folder it is in"_s)});
            // An app or setting whose name begins like this has 70, one that only mentions it has 50.
            match.setCategoryRelevance(file.fit > 2 ? 60 : 40);
            match.setRelevance(1 - 0.01 * matches.size());
            matches << match;
        }
        context.addMatches(matches);
    }

    void run(const KRunner::RunnerContext &, const KRunner::QueryMatch &match) override
    {
        if (match.selectedAction()) {
            KIO::highlightInFileManager(match.urls());
            return;
        }
        const QUrl url = match.urls().constFirst();
        const KService::Ptr with = KApplicationTrader::preferredService(QMimeDatabase().mimeTypeForUrl(url).name());
        KJob *job;
        if (with && (with->desktopEntryName() == "valcon-open"_L1 || with->desktopEntryName() == "valcon-store"_L1)) {
            auto store = new KIO::ApplicationLauncherJob(with); // OpenUrlJob refuses programs, and the store only shows the ways to run one
            store->setUrls({url});
            job = store;
        } else {
            job = new KIO::OpenUrlJob(url);
        }
        job->setUiDelegate(KIO::createDefaultJobUiDelegate(KJobUiDelegate::AutoHandlingEnabled, nullptr));
        job->start();
    }

private:
    struct Name {
        QString text;
        quint32 folder;
        bool isFolder;
    };

    // Every letter starts a new search and ends the one before, so this goes on where the last one stopped.
    void read(const KRunner::RunnerContext &context)
    {
        if (m_folders.empty()) {
            m_folders.push_back(QDir::homePath());
            m_forget.start();
        }
        const QDeadlineTimer deadline(3s);
        while (m_next < m_folders.size() && m_names.size() < mostNames && context.isValid() && !deadline.hasExpired()) {
            readFolder(m_next++);
        }
    }

    void readFolder(quint32 folder)
    {
        const int fd = open(QFile::encodeName(m_folders[folder]).constData(), O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC);
        DIR *dir = fd < 0 ? nullptr : fdopendir(fd);
        if (!dir) {
            return;
        }
        struct stat status;
        fstat(fd, &status);
        if (folder == 0) {
            m_disk = status.st_dev;
        }
        // Another disk or a server can be slow, or belong to a client.
        while (const dirent *entry = status.st_dev == m_disk ? readdir(dir) : nullptr) {
            if (entry->d_name[0] == '.' || m_names.size() == mostNames) {
                continue;
            }
            const QString name = QFile::decodeName(entry->d_name);
            const bool isFolder = entry->d_type == DT_DIR;
            if (isFolder && (noise.contains(name) || (folder == 0 && closed.contains(name)))) {
                continue;
            }
            m_names.push_back({name, folder, isFolder});
            if (isFolder) {
                m_folders.push_back(m_folders[folder] + u'/' + name);
            }
        }
        closedir(dir);
    }

    std::vector<QString> m_folders;
    std::vector<Name> m_names;
    quint32 m_next = 0;
    dev_t m_disk = 0;
    QTimer m_forget{this};
};

K_PLUGIN_CLASS_WITH_JSON(Files, "files.json")

#include "files.moc"
