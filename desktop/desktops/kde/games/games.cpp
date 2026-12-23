/*
 * Notices when a game may have started, so that game mode starts with it.
 *
 * KWin knows every window the moment it opens, so nothing has to look for games again and again.
 * Only a window that can be a game is passed on: one that fills the screen, or whose app is a game in
 * the menu or in the user's own list. valcon-game-check@.service then looks at its process.
 *
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <main.h>
#include <plugin.h>
#include <window.h>
#include <workspace.h>
#include <x11window.h>

#include <KService>

#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QFile>
#include <QRegularExpression>
#include <QSet>
#include <QStandardPaths>

#include "../x11pid.h"

class Games : public KWin::Plugin
{
    Q_OBJECT

public:
    Games()
    {
        connect(KWin::workspace(), &KWin::Workspace::windowAdded, this, &Games::watch);
    }

private:
    void watch(KWin::Window *window)
    {
        if (window->isInternal()) {
            return;
        }
        connect(window, &KWin::Window::fullScreenChanged, this, [this, window] { look(window); });
        look(window);
    }

    void look(KWin::Window *window)
    {
        // An app names itself. Only a name that a menu entry can have goes on.
        static const QRegularExpression proper(QStringLiteral("^[A-Za-z0-9._-]{1,150}$"));
        const QString app = proper.match(window->desktopFileName()).hasMatch() ? window->desktopFileName() : QString();
        if (!window->isFullScreen() && !inMenuAsGame(app)) {
            return;
        }
        pid_t pid = window->pid();
        if (const auto *x11 = qobject_cast<const KWin::X11Window *>(window)) {
            pid = x11Pid(KWin::kwinApp()->x11Connection(), x11->window());
        }
        // One look at each process is enough, and one more when it fills the screen for the first time.
        const auto key = std::pair(pid, window->isFullScreen());
        if (pid <= 1 || m_seen.contains(key)) {
            return;
        }
        m_seen.insert(key);
        // Later another process can get the same number.
        connect(window, &KWin::Window::closed, this, [this, key] { m_seen.remove(key); });
        auto call = QDBusMessage::createMethodCall(QStringLiteral("org.freedesktop.systemd1"), QStringLiteral("/org/freedesktop/systemd1"),
                                                   QStringLiteral("org.freedesktop.systemd1.Manager"), QStringLiteral("StartUnit"));
        call << QStringLiteral("valcon-game-check@%1:%2.service").arg(pid).arg(app) << QStringLiteral("replace");
        QDBusConnection::sessionBus().asyncCall(call);
    }

    static bool inMenuAsGame(const QString &app)
    {
        if (app.isEmpty()) {
            return false;
        }
        const QString own = QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation) + QStringLiteral("/valcon/games/yes/");
        if (QFile::exists(own + app)) {
            return true;
        }
        const auto entry = KService::serviceByDesktopName(app);
        return entry && entry->categories().contains(QLatin1String("Game"));
    }

    QSet<std::pair<pid_t, bool>> m_seen;
};

class KWIN_EXPORT GamesFactory : public KWin::PluginFactory
{
    Q_OBJECT
    Q_PLUGIN_METADATA(IID PluginFactory_iid FILE "metadata.json")
    Q_INTERFACES(KWin::PluginFactory)

public:
    std::unique_ptr<KWin::Plugin> create() const override
    {
        if (KWin::kwinApp()->operationMode() != KWin::Application::OperationModeWayland) {
            return nullptr;
        }
        return std::make_unique<Games>();
    }
};

#include "games.moc"
