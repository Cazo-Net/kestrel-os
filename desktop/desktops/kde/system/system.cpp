// What the desktop needs from the system: how busy the computer is, what the user worked on last,
// the launcher, and line icons that are drawn at once. Reading three small files costs far less than
// a service that watches the computer all the time.
#include <algorithm>

#include <KConfigGroup>
#include <KGlobalAccel>
#include <KPluginMetaData>
#include <KSharedConfig>
#include <LayerShellQt/Window>
#include <QAction>
#include <QColor>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QDBusPendingReply>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QFileSystemWatcher>
#include <QGuiApplication>
#include <QIcon>
#include <QImageReader>
#include <QJsonDocument>
#include <QJsonObject>
#include <QPainter>
#include <QPointer>
#include <QProcess>
#include <QQmlEngine>
#include <QQmlExtensionPlugin>
#include <QQuickItem>
#include <QQuickWindow>
#include <QScreen>
#include <QSGImageNode>
#include <QSGRectangleNode>
#include <QStandardPaths>
#include <QStorageInfo>
#include <QTimer>
#include <QUrl>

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

// The edge of the screen where one of Plasma's bars stands
static Qt::Edge edgeOf(const QWindow *bar)
{
    switch (LayerShellQt::Window::get(const_cast<QWindow *>(bar))->exclusiveEdge()) {
    case LayerShellQt::Window::AnchorLeft:
        return Qt::LeftEdge;
    case LayerShellQt::Window::AnchorTop:
        return Qt::TopEdge;
    case LayerShellQt::Window::AnchorRight:
        return Qt::RightEdge;
    default:
        return Qt::BottomEdge;
    }
}

// One piece of the bar. The pieces are bars of their own to Plasma, so this makes them act as one:
//
// - Each bar that keeps room free of windows would push the next one away from the edge, so only the piece with
//   the applications does, for all of them. Plasma leaves out the gap below a floating bar, because its own bars
//   go to the edge when a window comes near.
// - Where the bar hides, all pieces come when one is used or the pointer touches the edge anywhere, and go together.
// - With "dodgewindows" the bar gives way only to a window of full size, see hook 0640 for Panel.qml. Until then it keeps
//   its room free, which Plasma doesn't do in that mode.
// - The applications learn how much space there is until the next piece.
class Room : public QQuickItem
{
    Q_OBJECT
    Q_PROPERTY(int gap MEMBER m_gap)    // around the bar. -1: no room, beside the piece with the applications
    Q_PROPERTY(bool called READ called NOTIFY calledChanged)    // the bar is used, so this piece has to show too
    Q_PROPERTY(int space READ space NOTIFY spaceChanged)        // from this item to the next piece

public:
    explicit Room(QQuickItem *parent = nullptr)
        : QQuickItem(parent)
    {
        s_all.append(this);
        setFlag(ItemHasContents);
        // As long as Plasma waits before it hides a bar
        m_leave.setInterval(500);
        m_touch.setInterval(1200);  // for the pointer to arrive on the bar
        for (QTimer *timer : {&m_leave, &m_touch}) {
            timer->setSingleShot(true);
            connect(timer, &QTimer::timeout, this, &Room::decide);
        }
    }

    ~Room() override
    {
        s_all.removeOne(this);
        tellSpace();
    }

    bool called() const
    {
        return m_called;
    }

    int space() const
    {
        return m_space;
    }

    /** The pointer has touched the edge of this display. */
    static void touch(const QString &screen)
    {
        for (Room *room : std::as_const(s_all)) {
            if (room->m_bar && room->m_bar->screen() && room->m_bar->screen()->name() == screen) {
                room->call(true);
                room->m_touch.start();
            }
        }
    }

Q_SIGNALS:
    void calledChanged();
    void spaceChanged();

protected:
    void itemChange(ItemChange change, const ItemChangeData &data) override
    {
        if (change == ItemSceneChange) {
            if (m_bar) {
                m_bar->disconnect(this);
                LayerShellQt::Window::get(m_bar)->disconnect(this);
                m_bar->removeEventFilter(this);
            }
            m_bar = data.window && data.window->inherits("PanelView") ? data.window : nullptr;
            if (m_bar) {
                connect(LayerShellQt::Window::get(m_bar), &LayerShellQt::Window::exclusionZoneChanged, this, &Room::keep);
                connect(m_bar, SIGNAL(visibilityModeChanged()), this, SLOT(follow()));
                QMetaObject::invokeMethod(this, &Room::follow, Qt::QueuedConnection);     // when the gap and the bar's content are known
                m_bar->installEventFilter(this);
                for (auto changed : {&QWindow::xChanged, &QWindow::yChanged, &QWindow::widthChanged, &QWindow::heightChanged}) {
                    connect(m_bar, changed, this, &Room::tellSpace);
                }
            }
            tellSpace();
        }
        QQuickItem::itemChange(change, data);
    }

    void geometryChange(const QRectF &now, const QRectF &before) override
    {
        QQuickItem::geometryChange(now, before);
        measure();
    }

    // KWin hears about the room with the bar's next picture, and there is none as long as nothing in it changes.
    // So this changes one pixel that nobody can see.
    QSGNode *updatePaintNode(QSGNode *old, UpdatePaintNodeData *) override
    {
        auto node = static_cast<QSGRectangleNode *>(old);
        if (!node) {
            node = window()->createRectangleNode();
            node->setRect(0, 0, 1, 1);
        }
        node->setColor(QColor(0, 0, 0, node->color().alpha() == 1 ? 2 : 1));
        return node;
    }

    bool eventFilter(QObject *object, QEvent *event) override
    {
        switch (event->type()) {
        case QEvent::Enter:
        case QEvent::DragEnter:
            m_pointer = true;
            decide();
            break;
        case QEvent::Leave:
        case QEvent::DragLeave:
        case QEvent::Drop:
            m_pointer = false;
            m_leave.start();
            break;
        default:
            break;
        }
        return QQuickItem::eventFilter(object, event);
    }

private Q_SLOTS:
    void follow()
    {
        const QList<QQuickItem *> items = m_bar ? m_bar->contentItem()->childItems() : QList<QQuickItem *>();
        const auto content = std::find_if(items.begin(), items.end(), [](QQuickItem *item) { return item->property("touchingWindow").isValid(); });
        m_content = content == items.end() ? nullptr : *content;
        if (m_content) {
            connect(m_content, SIGNAL(touchingWindowChanged()), this, SLOT(keep()), Qt::UniqueConnection);
        }
        keep();
    }

    void keep()
    {
        if (!m_bar) {
            return;
        }
        auto bar = LayerShellQt::Window::get(m_bar);
        const bool gives = m_bar->property("visibilityMode").toInt() == 2;      // PanelView::DodgeWindows
        // 0: the bar hides or lets windows go below it.
        const bool free = gives ? m_content && !m_content->property("touchingWindow").toBool() : bar->exclusionZone() > 0;
        const int room = m_gap < 0 ? -1 : free ? m_bar->property("thickness").toInt() + m_gap : 0;
        if (bar->exclusionZone() != room) {
            bar->setExclusiveZone(room);
            update();
            // Now: a bar that has just gone gets no more time to draw from KWin.
            QCoreApplication::postEvent(m_bar, new QEvent(QEvent::UpdateRequest));
        }
    }

private:
    QList<Room *> together() const
    {
        QList<Room *> pieces;
        for (Room *room : std::as_const(s_all)) {
            if (m_bar && room->m_bar && room->m_bar->screen() == m_bar->screen() && edgeOf(room->m_bar) == edgeOf(m_bar)) {
                pieces.append(room);
            }
        }
        return pieces;
    }

    /** Whether someone uses this piece: the pointer is on it or on its way, or a menu or a pop-up of it is open. */
    bool used()
    {
        const QWindowList windows = QGuiApplication::topLevelWindows();
        return m_pointer || m_touch.isActive() || std::any_of(windows.begin(), windows.end(), [this](QWindow *window) {
            if (window->transientParent() != m_bar || !window->isVisible() || window->flags().testFlag(Qt::ToolTip)) {
                return false;
            }
            connect(window, &QWindow::visibleChanged, &m_leave, qOverload<>(&QTimer::start), Qt::UniqueConnection);
            return true;
        });
    }

    void decide()
    {
        const QList<Room *> pieces = together();
        const bool used = std::any_of(pieces.begin(), pieces.end(), [](Room *room) { return room->used(); });
        for (Room *room : pieces) {
            room->call(used);
        }
    }

    void call(bool called)
    {
        if (called != m_called) {
            m_called = called;
            Q_EMIT calledChanged();
        }
    }

    static void tellSpace()
    {
        for (Room *room : std::as_const(s_all)) {
            QMetaObject::invokeMethod(room, &Room::measure, Qt::QueuedConnection);
        }
    }

    void measure()
    {
        if (!m_bar || !m_bar->screen()) {
            return;
        }
        const Qt::Edge edge = edgeOf(m_bar);
        const bool upright = edge == Qt::LeftEdge || edge == Qt::RightEdge;
        const QRect screen = m_bar->screen()->geometry();
        const int own = upright ? m_bar->y() : m_bar->x();
        int end = upright ? screen.bottom() + 1 : screen.right() + 1;
        for (const Room *room : together()) {
            const int start = upright ? room->m_bar->y() : room->m_bar->x();
            if (start > own) {
                end = std::min(end, start);
            }
        }
        const QPointF here = mapToScene({});
        const int space = end - own - qRound(upright ? here.y() : here.x());
        if (space != m_space) {
            m_space = space;
            Q_EMIT spaceChanged();
        }
    }

    static inline QList<Room *> s_all;
    QPointer<QQuickWindow> m_bar;
    QPointer<QQuickItem> m_content;     // the root of Panel.qml
    QTimer m_leave, m_touch;
    int m_gap = -1, m_space = 0;
    bool m_pointer = false, m_called = false;
};

// One object for all widgets: the bar tells the home screen here where it hides. KWin has one too,
// and hears over D-Bus from the dock which application is opening.
class Shell : public QObject
{
    Q_OBJECT
    Q_PROPERTY(int hiddenBar MEMBER m_hiddenBar NOTIFY changed)   // Plasma's number for the edge, 0 while the bar shows all the time
    Q_PROPERTY(QObject *kept MEMBER m_kept NOTIFY changed)       // the settings of the widget with the applications
    Q_PROPERTY(int barScreen MEMBER m_barScreen NOTIFY changed)

    Q_PROPERTY(QColor mark READ mark NOTIFY markChanged)     // the falcon and the marks of open applications. Plasma hands no such color to widgets.
    Q_PROPERTY(QString opening MEMBER m_opening NOTIFY openingChanged)      // the icon of the application that is opening
    Q_PROPERTY(QString webSearch READ webSearch CONSTANT)    // what KRunner calls its web search, in the user's language
    Q_PROPERTY(bool plain READ plain CONSTANT)      // drawing without 3D, where KWin has no effects

public:
    explicit Shell(QObject *parent = nullptr)
        : QObject(parent)
    {
        qGuiApp->installEventFilter(this);
        QDBusConnection::sessionBus().connect(QString(), QStringLiteral("/com/cazonet/valcon/Edge"), QStringLiteral("com.cazonet.valcon.Edge"),
                                              QStringLiteral("touched"), this, SLOT(touch(QString)));
        // KDE tells programs about new colors before it saves them, so the mark is read again after that.
        // A saved file is a new file: the watch has to be set again each time.
        m_saved.setSingleShot(true);
        m_saved.setInterval(200);
        connect(&m_colors, &QFileSystemWatcher::fileChanged, &m_saved, qOverload<>(&QTimer::start));
        connect(&m_saved, &QTimer::timeout, this, &Shell::readMark);
        readMark();
    }

    bool eventFilter(QObject *object, QEvent *event) override
    {
        if (object == qGuiApp && event->type() == QEvent::ApplicationPaletteChange) {
            readMark();
        }
        return QObject::eventFilter(object, event);
    }

    void readMark()
    {
        const QString file = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QStringLiteral("/kdeglobals");
        m_colors.removePath(file);
        m_colors.addPath(file);
        Q_EMIT markChanged();
    }

    static QColor mark()
    {
        const auto config = KSharedConfig::openConfig(QStringLiteral("kdeglobals"));
        config->reparseConfiguration();
        // From the theme's own file: in kdeglobals KDE puts the user's accent color in its place, and that
        // is for buttons and selections.
        const QString scheme = QStringLiteral("color-schemes/%1.colors").arg(config->group(QStringLiteral("General")).readEntry("ColorScheme"));
        const QString file = QStandardPaths::locate(QStandardPaths::GenericDataLocation, scheme);
        const KConfig theme(file.isEmpty() ? QStringLiteral("kdeglobals") : file, KConfig::SimpleConfig);
        return theme.group(QStringLiteral("Colors:Window")).readEntry("ForegroundActive", QColor(255, 154, 31));
    }

    static bool plain()
    {
        return qEnvironmentVariable("QT_QUICK_BACKEND") == QLatin1String("software");
    }

    QString webSearch() const
    {
        static const QString name = KPluginMetaData(QStringLiteral("kf6/krunner/krunner_webshortcuts")).name();
        return name;
    }

    /** Whether an icon can be drawn. That of a program can have a name that no icon theme knows, or a file that is not there. */
    Q_INVOKABLE bool hasPicture(const QVariant &icon) const
    {
        if (icon.typeId() != QMetaType::QIcon) {
            return true;
        }
        const auto picture = icon.value<QIcon>();
        return !picture.isNull() && !picture.pixmap(48).isNull();
    }

    /** Tell KWin which application is opening. An empty icon: it is there. */
    Q_INVOKABLE void tellOpening(const QVariant &icon) const
    {
        QDBusMessage message = QDBusMessage::createSignal(QStringLiteral("/com/cazonet/valcon/Opening"), QStringLiteral("com.cazonet.valcon.Opening"), QStringLiteral("changed"));
        message << (icon.isNull() ? QString() : icon.value<QIcon>().name());
        QDBusConnection::sessionBus().send(message);
    }

    Q_INVOKABLE void hearOpening()
    {
        QDBusConnection::sessionBus().connect(QString(), QStringLiteral("/com/cazonet/valcon/Opening"), QStringLiteral("com.cazonet.valcon.Opening"),
                                              QStringLiteral("changed"), this, SLOT(setOpening(QString)));
    }

    /** The same way, KWin tells the bar that the pointer has touched the edge where it hides. */
    Q_INVOKABLE void tellTouch(const QString &screen) const
    {
        QDBusMessage message = QDBusMessage::createSignal(QStringLiteral("/com/cazonet/valcon/Edge"), QStringLiteral("com.cazonet.valcon.Edge"), QStringLiteral("touched"));
        message << screen;
        QDBusConnection::sessionBus().send(message);
    }

    /** The part of a screen that no bar takes. Plasma's answer has room for three bars where ours stands, one for each piece. */
    Q_INVOKABLE QRectF freeRoom(const QRectF &plasmas, const QRectF &screen) const
    {
        int left = 0, top = 0, right = 0, bottom = 0;
        const QWindowList windows = QGuiApplication::topLevelWindows();
        for (const QWindow *bar : windows) {
            if (bar->inherits("PanelView") && bar->isVisible() && bar->screen() && QRectF(bar->screen()->geometry()) == screen) {
                const int room = bar->property("thickness").toInt() + (bar->property("floating").toBool() ? 12 : 0);     // as in plasma-style/generate.py
                const Qt::Edge edge = edgeOf(bar);
                int &side = edge == Qt::LeftEdge ? left : edge == Qt::TopEdge ? top : edge == Qt::RightEdge ? right : bottom;
                side = std::max(side, room);
            }
        }
        // Plasma leaves out the bars that hide.
        return QRectF(0, 0, screen.width(), screen.height()).adjusted(std::min<qreal>(left, plasmas.left()), std::min<qreal>(top, plasmas.top()),
            -std::min<qreal>(right, screen.width() - plasmas.right()), -std::min<qreal>(bottom, screen.height() - plasmas.bottom()));
    }

    /** The icon of an installed application, for its link on the desktop. Anything else has none here. */
    Q_INVOKABLE QString applicationIcon(const QUrl &entry) const
    {
        const QString path = QFileInfo(entry.toLocalFile()).canonicalFilePath();   // where the link leads
        const QStringList places = QStandardPaths::standardLocations(QStandardPaths::ApplicationsLocation);
        const bool installed = std::any_of(places.begin(), places.end(), [&path](const QString &place) { return path.startsWith(place + QLatin1Char('/')); });
        QFile file(path);
        if (!installed || !path.endsWith(QLatin1String(".desktop")) || !file.open(QIODevice::ReadOnly)) {
            return {};
        }
        while (!file.atEnd()) {
            const QByteArray line = file.readLine(4096);
            if (line.startsWith("Icon=")) {
                return QString::fromUtf8(line.mid(5)).trimmed();
            }
        }
        return {};
    }

    Q_INVOKABLE void openLauncher() const
    {
        QDBusConnection::sessionBus().asyncCall(QDBusMessage::createMethodCall(QStringLiteral("org.kde.plasmashell"), QStringLiteral("/PlasmaShell"),
                                                                               QStringLiteral("org.kde.PlasmaShell"), QStringLiteral("activateLauncherMenu")));
    }

    /** From now on Meta+Space asks for the search window. Plasma keeps the keys, and the user can change them. */
    Q_INVOKABLE void listenForSearch(const QString &name)
    {
        if (m_search) {
            return;
        }
        m_search = new QAction(name, this);
        m_search->setObjectName(QStringLiteral("search"));
        m_search->setProperty("componentName", QStringLiteral("valcon"));
        m_search->setProperty("componentDisplayName", QStringLiteral("Valcon"));
        connect(m_search, &QAction::triggered, this, [this] {
            // On the display that the user works on, and only KWin knows which one that is.
            auto call = QDBusMessage::createMethodCall(QStringLiteral("org.kde.KWin"), QStringLiteral("/KWin"),
                                                       QStringLiteral("org.kde.KWin"), QStringLiteral("activeOutputName"));
            auto watcher = new QDBusPendingCallWatcher(QDBusConnection::sessionBus().asyncCall(call, 1000), this);
            connect(watcher, &QDBusPendingCallWatcher::finished, this, [this](QDBusPendingCallWatcher *call) {
                call->deleteLater();
                const QDBusPendingReply<QString> name = *call;
                const QScreen *screen = QGuiApplication::primaryScreen();
                for (const QScreen *known : QGuiApplication::screens()) {
                    if (name.isValid() && known->name() == name.value()) {
                        screen = known;
                    }
                }
                if (screen) {
                    Q_EMIT searchAsked(screen->geometry());
                }
            });
        });
        const QList<QKeySequence> keys{Qt::META | Qt::Key_Space, Qt::ALT | Qt::Key_Space};
        KGlobalAccel::self()->setDefaultShortcut(m_search, keys);
        KGlobalAccel::self()->setShortcut(m_search, keys);
    }

    Q_INVOKABLE void start(const QString &program, const QStringList &arguments = {}) const
    {
        QProcess::startDetached(program, arguments, QDir::homePath());
    }

    /** A home folder can be older than these bars. */
    Q_INVOKABLE void renew() const
    {
        QProcess::startDetached(QStringLiteral("valcon-desktop"), {QStringLiteral("renew")});
    }

Q_SIGNALS:
    void changed();
    void openingChanged();
    void markChanged();
    void searchAsked(const QRect &screen);

private Q_SLOTS:
    void touch(const QString &screen)
    {
        Room::touch(screen);
    }

    void setOpening(const QString &icon)
    {
        m_opening = icon;
        Q_EMIT openingChanged();
    }

private:
    QString m_opening;
    QAction *m_search = nullptr;
    QFileSystemWatcher m_colors;   // where the chosen theme stands
    QTimer m_saved;
    int m_hiddenBar = 0, m_barScreen = -1;
    QPointer<QObject> m_kept;
};

// A drawing from /usr/share/valcon/lines in one color. Kirigami's Icon can show it too, but looks for
// its name in the whole icon theme first. That takes 15 ms for each icon, and the launcher has 26.
class Line : public QQuickItem
{
    Q_OBJECT
    Q_PROPERTY(QString name MEMBER m_name WRITE setName)
    Q_PROPERTY(QColor color MEMBER m_color WRITE setColor)

public:
    explicit Line(QQuickItem *parent = nullptr)
        : QQuickItem(parent)
    {
        setFlag(ItemHasContents);
    }

    void setName(const QString &name)
    {
        m_name = name;
        draw();
    }

    void setColor(const QColor &color)
    {
        m_color = color;
        draw();
    }

protected:
    void geometryChange(const QRectF &now, const QRectF &before) override
    {
        QQuickItem::geometryChange(now, before);
        update();
    }

    void itemChange(ItemChange change, const ItemChangeData &data) override
    {
        if (change == ItemDevicePixelRatioHasChanged) {
            update();
        }
        QQuickItem::itemChange(change, data);
    }

    QSGNode *updatePaintNode(QSGNode *old, UpdatePaintNodeData *) override
    {
        const qreal ratio = window()->effectiveDevicePixelRatio();
        const QSize size = (this->size() * ratio).toSize();
        if (m_name.isEmpty() || size.isEmpty()) {
            delete old;
            return nullptr;
        }
        auto node = static_cast<QSGImageNode *>(old);
        if (!node || m_stale || m_drawn != size) {
            QImageReader reader(QStringLiteral("/usr/share/valcon/lines/%1.line.svg").arg(m_name), "svg");
            reader.setScaledSize(size);
            QImage picture = reader.read();
            if (picture.isNull()) {
                qWarning("%s: %s", qPrintable(reader.fileName()), qPrintable(reader.errorString()));
                delete old;
                return nullptr;
            }
            QPainter painter(&picture);
            painter.setCompositionMode(QPainter::CompositionMode_SourceIn);
            painter.fillRect(picture.rect(), m_color);
            painter.end();
            if (!node) {
                node = window()->createImageNode();
                node->setOwnsTexture(true);
                node->setFiltering(QSGTexture::Linear);
            }
            node->setTexture(window()->createTextureFromImage(picture, QQuickWindow::TextureCanUseAtlas));
            m_drawn = size;
            m_stale = false;
        }
        // On whole pixels of the display the lines stay sharp.
        const QPointF at = mapToScene({}) * ratio;
        node->setRect(QRectF((QPointF(at.toPoint()) - at) / ratio, QSizeF(size) / ratio));
        return node;
    }

private:
    void draw()
    {
        m_stale = true;
        update();
    }

    QString m_name;
    QColor m_color;
    QSize m_drawn;
    bool m_stale = true;
};

// A timer that also runs while nothing on the desktop moves. QML's own Timer belongs to the animations: right
// after login it stood still until the first menu opened.
class Clock : public QTimer
{
    Q_OBJECT
    Q_PROPERTY(bool running READ isActive WRITE setRunning)

public:
    explicit Clock(QObject *parent = nullptr)
        : QTimer(parent)
    {
    }

    void setRunning(bool running)
    {
        if (running != isActive()) {
            running ? start() : stop();
        }
    }
};

class ValconSystemPlugin : public QQmlExtensionPlugin
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID QQmlExtensionInterface_iid)
public:
    void registerTypes(const char *uri) override
    {
        qmlRegisterType<Clock>(uri, 1, 0, "Clock");
        qmlRegisterType<Line>(uri, 1, 0, "Line");
        qmlRegisterType<Load>(uri, 1, 0, "Load");
        qmlRegisterType<Work>(uri, 1, 0, "Work");
        qmlRegisterType<Room>(uri, 1, 0, "Room");
        qmlRegisterSingletonType<Shell>(uri, 1, 0, "Shell", [](QQmlEngine *, QJSEngine *) {
            return new Shell;
        });
    }
};

#include "system.moc"
