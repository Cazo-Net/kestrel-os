# Crash recovery

A frozen or crashed app should never be a reason to restart the computer. No part of this
runs in the background, except for one sleeping thread in the window manager.

| What happens | What Valcon does |
| --- | --- |
| An app freezes | `Meta+Shift+Q` asks, then ends it with everything it started, and offers to open it again |
| A Steam game freezes | The same. The game and its Windows helpers end, Steam stays open |
| A Windows game without Steam freezes | The same. Only that game ends |
| An app in Client mode freezes | The question says that all windows of this client close, and then ends the workspace |
| An app crashes | One sentence says so, with an **Open again** button |
| An app doesn't start because a part is missing, or its file can't run here | One sentence says so |
| The bar crashes | It comes back. If it keeps crashing, it comes back with the standard layout, and yours is kept |
| The bar freezes | `Meta+Shift+Q` with no app active, or **Restart the Bar and Desktop** in the launcher |
| The window manager crashes, or hangs for 30 seconds | It starts again. Apps made with Qt, such as Valcon's own, stay open. Others, such as Firefox and games, close |
| Sound or network stops | It starts again, however often |
| An app fills the memory | The kernel ends the process that uses the most, such as one browser tab, before the computer freezes. If that was a game, a message says so |

Nothing is closed without a question, with one exception: when memory runs out there is no
time to ask. The screen stays locked if the window manager crashes behind the lock screen.

KWin's own `Meta+Ctrl+Esc` is still there. It ends the window that you click, without a
question and without what the app started.

## What still needs a restart

- The kernel or a graphics driver stops responding, so that the mouse pointer stands still for
  more than a minute. NVIDIA's driver does this more often than others.
- A program waits for a disk or driver that does not answer. The question then says so. The rest
  of the computer keeps working.
- The system's message bus (`dbus-daemon`) crashes.

## How it works

| Part | Where |
| --- | --- |
| Shortcut, bringing the question to the front, watching for a hang | `rescue.cpp`, a KWin plugin |
| The question, the messages | `includes/usr/bin/valcon-rescue` |
| Finding and ending what belongs to an app | `includes/usr/lib/valcon-rescue/apps.py` |
| Restarts, memory protection, and a message for each failed app | `50-valcon-rescue.conf` files in `includes/usr/lib/systemd/` |
| When the kernel ends a program | `includes/usr/lib/tmpfiles.d/valcon-rescue.conf` |

- The shortcut is a plugin and not a script, because a game that holds the keyboard switches
  off all of KWin's shortcuts, also when it hangs. KWin loads a plugin only if it was
  built for the same KWin version, so rebuild it with each new KWin.
- KDE's and Firefox's own crash report forms are off. A report can carry a client's data.

## Test

`tests/rescue_test.py` crashes, freezes and overfills a virtual machine.
