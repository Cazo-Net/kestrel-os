/*
 * The part of crash recovery that has to live in the window manager.
 *
 * 1. Meta+Shift+Q starts valcon-rescue@PID.service for the active window. A game that holds
 *    the keyboard also switches off all shortcuts, and it keeps doing so when it hangs, so
 *    this one is watched for at a place where nothing can hold it back.
 * 2. The question about the frozen app comes to the front, over a full screen game too.
 * 3. If the window manager itself hangs, it ends itself. kwin_wayland_wrapper then starts
 *    it again on the same socket, and apps made with Qt connect again and stay open.
 *
 * SPDX-License-Identifier: GPL-3.0-only
 */
#include <input.h>
#include <input_event.h>
#include <input_event_spy.h>
#include <main.h>
#include <plugin.h>
#include <wayland_server.h>
#include <window.h>
#include <workspace.h>
#include <x11window.h>

#include <KGlobalAccel>

#include <QAction>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCall>
#include <QDebug>
#include <QTimer>

#include <atomic>
#include <chrono>
#include <condition_variable>
#include <csignal>
#include <mutex>
#include <thread>

#include <xcb/res.h>

using namespace std::chrono_literals;

namespace
{
const QString NAME = QStringLiteral("valcon-rescue");

/* The process behind an X11 window as the X server knows it. What the window says about
 * itself can be wrong or a lie. 0 if the server doesn't know. */
pid_t x11Pid(xcb_connection_t *x, xcb_window_t window)
{
    if (!x || !window) {
        return 0;
    }
    const xcb_res_client_id_spec_t spec{window, XCB_RES_CLIENT_ID_MASK_LOCAL_CLIENT_PID};
    auto *reply = xcb_res_query_client_ids_reply(x, xcb_res_query_client_ids(x, 1, &spec), nullptr);
    pid_t pid = 0;
    if (reply) {
        for (auto it = xcb_res_query_client_ids_ids_iterator(reply); it.rem; xcb_res_client_id_value_next(&it)) {
            if ((it.data->spec.mask & XCB_RES_CLIENT_ID_MASK_LOCAL_CLIENT_PID) && it.data->length >= 4) {
                pid = pid_t(*xcb_res_client_id_value_value(it.data));
            }
        }
        free(reply);
    }
    return pid;
}

/* Ends this process when its main thread has done nothing for about 30 seconds. It counts its
 * own wake-ups, not the clock, so that sleep or a paused virtual machine is not a hang. */
class Watchdog
{
public:
    Watchdog()
        : m_thread([this] {
            std::unique_lock lock(m_mutex);
            int missed = 0;
            while (!m_stop.wait_for(lock, 5s, [this] { return m_done; })) {
                missed = m_alive.exchange(false) ? 0 : missed + 1;
                if (missed >= 6) {
                    qCritical("valcon-rescue: the window manager hangs, so it is started again");
                    std::signal(SIGABRT, SIG_DFL);
                    std::abort();
                }
            }
        })
    {
        QObject::connect(&m_beat, &QTimer::timeout, &m_beat, [this] { m_alive = true; });
        m_beat.setTimerType(Qt::VeryCoarseTimer);
        m_beat.start(4s);
    }

    ~Watchdog()
    {
        {
            std::lock_guard lock(m_mutex);
            m_done = true;
        }
        m_stop.notify_all();
        m_thread.join();
    }

private:
    std::atomic<bool> m_alive = true;
    bool m_done = false;
    std::mutex m_mutex;
    std::condition_variable m_stop;
    QTimer m_beat;
    std::thread m_thread;
};
}

class Rescue : public KWin::Plugin, public KWin::InputEventSpy
{
    Q_OBJECT

public:
    Rescue()
    {
        m_action.setObjectName(QStringLiteral("Valcon Rescue"));
        m_action.setText(QStringLiteral("Close a Frozen App"));
        m_action.setProperty("componentName", QStringLiteral("kwin"));
        KGlobalAccel::setGlobalShortcut(&m_action, QKeySequence(Qt::META | Qt::SHIFT | Qt::Key_Q));
        connect(&m_action, &QAction::triggered, this, &Rescue::ask);
        connect(KWin::workspace(), &KWin::Workspace::windowAdded, this, &Rescue::bringForward);
        KWin::input()->installInputEventSpy(this);
    }

    void keyboardKey(KWin::KeyboardKeyEvent *event) override
    {
        // Without a held keyboard the action above does it.
        if (event->state != KWin::KeyboardKeyState::Pressed || !(event->modifiers & Qt::META)
            || !KWin::waylandServer()->isKeyboardShortcutsInhibited()) {
            return;
        }
        const QKeySequence pressed(event->modifiersRelevantForGlobalShortcuts | event->key);
        if (KGlobalAccel::self()->shortcut(&m_action).contains(pressed)) {
            QTimer::singleShot(0, this, &Rescue::ask);
        }
    }

private:
    void ask()
    {
        if (KWin::waylandServer()->isScreenLocked()) {
            return;
        }
        pid_t pid = 0;
        if (const auto *window = KWin::workspace()->activeWindow()) {
            if (window->desktopFileName() == NAME) {
                return; // the question is already there
            }
            pid = window->pid();
            if (const auto *x11 = qobject_cast<const KWin::X11Window *>(window)) {
                pid = x11Pid(KWin::kwinApp()->x11Connection(), x11->window());
            }
        }
        auto call = QDBusMessage::createMethodCall(QStringLiteral("org.freedesktop.systemd1"), QStringLiteral("/org/freedesktop/systemd1"),
                                                   QStringLiteral("org.freedesktop.systemd1.Manager"), QStringLiteral("StartUnit"));
        call << QStringLiteral("valcon-rescue@%1.service").arg(pid) << QStringLiteral("replace");
        QDBusConnection::sessionBus().asyncCall(call);
    }

    void bringForward(KWin::Window *window)
    {
        if (window->desktopFileName() == NAME) {
            window->setOnAllDesktops(true);
            window->setKeepAbove(true);
            window->setSkipTaskbar(true);
            KWin::workspace()->activateWindow(window, true);
        }
    }

    QAction m_action;
    Watchdog m_watchdog;
};

class KWIN_EXPORT RescueFactory : public KWin::PluginFactory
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
        return std::make_unique<Rescue>();
    }
};

#include "rescue.moc"
