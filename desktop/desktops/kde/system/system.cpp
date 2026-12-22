// What the home screen needs from the system: how busy the computer is, what the user worked on
// last, and the launcher. Reading three small files costs far less than a service that watches the
// computer all the time.
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QDir>
#include <QFile>
#include <QFileSystemWatcher>
#include <QJsonDocument>
#include <QJsonObject>
#include <QQmlEngine>
#include <QQmlExtensionPlugin>
#include <QStandardPaths>
#include <QStorageInfo>
#include <QTimer>

class Load : public QObject
{
    Q_OBJECT
    Q_PROPERTY(bool running MEMBER m_running WRITE setRunning)
    Q_PROPERTY(int processor MEMBER m_processor NOTIFY changed)   // all in percent
    Q_PROPERTY(int memory MEMBER m_memory NOTIFY changed)
    Q_PROPERTY(int disk MEMBER m_disk NOTIFY changed)

public:
    explicit Load(QObject *parent = nullptr)
        : QObject(parent)
    {
        m_timer.setInterval(4000);
        m_timer.setTimerType(Qt::VeryCoarseTimer);
        connect(&m_timer, &QTimer::timeout, this, &Load::read);
    }

    void setRunning(bool running)
    {
        if (running == m_running) {
            return;
        }
        m_running = running;
        if (running) {
            read();
            m_timer.start();
        } else {
            m_timer.stop();
        }
    }

Q_SIGNALS:
    void changed();

private:
    void read()
    {
        const int before[] = {m_processor, m_memory, m_disk};

        // user nice system idle iowait irq softirq steal
        QFile stat(QStringLiteral("/proc/stat"));
        if (stat.open(QIODevice::ReadOnly)) {
            const QList<QByteArray> words = stat.readLine().simplified().split(' ').mid(1, 8);
            quint64 all = 0, idle = 0;
            for (int i = 0; i < words.size(); ++i) {
                all += words[i].toULongLong();
                idle += i == 3 || i == 4 ? words[i].toULongLong() : 0;
            }
            if (all > m_all) {
                m_processor = qRound(100. - 100. * (idle - m_idle) / (all - m_all));
            }
            m_all = all;
            m_idle = idle;
        }

        QFile info(QStringLiteral("/proc/meminfo"));
        if (info.open(QIODevice::ReadOnly)) {
            double total = 0, available = 0;
            for (QByteArray line = info.readLine(); !line.isEmpty() && !(total && available); line = info.readLine()) {
                const QList<QByteArray> words = line.simplified().split(' ');
                if (words.value(0) == "MemTotal:") {
                    total = words.value(1).toDouble();
                } else if (words.value(0) == "MemAvailable:") {
                    available = words.value(1).toDouble();
                }
            }
            if (total > 0) {
                m_memory = qRound(100. - 100. * available / total);
            }
        }

        const QStorageInfo home(QStandardPaths::writableLocation(QStandardPaths::HomeLocation));
        if (home.bytesTotal() > 0) {
            m_disk = qRound(100. - 100. * home.bytesAvailable() / home.bytesTotal());
        }

        if (before[0] != m_processor || before[1] != m_memory || before[2] != m_disk) {
            Q_EMIT changed();
        }
    }

    QTimer m_timer;
    bool m_running = false;
    int m_processor = 0, m_memory = 0, m_disk = 0;
    quint64 m_all = 0, m_idle = 0;
};

// The task that an application would like the user to go on with. It writes a small JSON file:
//   {"title": "example.com recon", "progress": 62, "text": "41 hosts found, 3 to look at", "app": "valcon-recon"}
// and removes it when there is nothing left to do.
class Work : public QObject
{
    Q_OBJECT
    Q_PROPERTY(QString title MEMBER m_title NOTIFY changed)
    Q_PROPERTY(QString text MEMBER m_text NOTIFY changed)
    Q_PROPERTY(QString app MEMBER m_app NOTIFY changed)
    Q_PROPERTY(int progress MEMBER m_progress NOTIFY changed)     // in percent, -1 without one

public:
    explicit Work(QObject *parent = nullptr)
        : QObject(parent)
        , m_folder(QStandardPaths::writableLocation(QStandardPaths::GenericStateLocation) + QStringLiteral("/valcon"))
    {
        QDir().mkpath(m_folder);
        m_watcher.addPath(m_folder);
        connect(&m_watcher, &QFileSystemWatcher::directoryChanged, this, &Work::read);
        connect(&m_watcher, &QFileSystemWatcher::fileChanged, this, &Work::read);
        read();
    }

Q_SIGNALS:
    void changed();

private:
    void read()
    {
        QFile file(m_folder + QStringLiteral("/continue.json"));
        QJsonObject work;
        if (file.size() < 10000 && file.open(QIODevice::ReadOnly)) {
            work = QJsonDocument::fromJson(file.readAll()).object();
            m_watcher.addPath(file.fileName());
        }
        m_title = work[QLatin1String("title")].toString();
        m_text = work[QLatin1String("text")].toString();
        m_app = work[QLatin1String("app")].toString();
        m_progress = qBound(-1, work[QLatin1String("progress")].toInt(-1), 100);
        Q_EMIT changed();
    }

    const QString m_folder;
    QFileSystemWatcher m_watcher;
    QString m_title, m_text, m_app;
    int m_progress = -1;
};

// One object for all widgets: the bar tells the home screen here where it hides.
class Shell : public QObject
{
    Q_OBJECT
    Q_PROPERTY(int hiddenBar MEMBER m_hiddenBar NOTIFY changed)   // Plasma's number for the edge, 0 while the bar shows all the time
    Q_PROPERTY(int barScreen MEMBER m_barScreen NOTIFY changed)

public:
    using QObject::QObject;

    Q_INVOKABLE void openLauncher() const
    {
        QDBusConnection::sessionBus().asyncCall(QDBusMessage::createMethodCall(QStringLiteral("org.kde.plasmashell"), QStringLiteral("/PlasmaShell"),
                                                                               QStringLiteral("org.kde.PlasmaShell"), QStringLiteral("activateLauncherMenu")));
    }

Q_SIGNALS:
    void changed();

private:
    int m_hiddenBar = 0, m_barScreen = -1;
};

class ValconSystemPlugin : public QQmlExtensionPlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QQmlExtensionInterface_iid)
public:
    void registerTypes(const char *uri) override
    {
        qmlRegisterType<Load>(uri, 1, 0, "Load");
        qmlRegisterType<Work>(uri, 1, 0, "Work");
        qmlRegisterSingletonType<Shell>(uri, 1, 0, "Shell", [](QQmlEngine *, QJSEngine *) {
            return new Shell;
        });
    }
};

#include "system.moc"
