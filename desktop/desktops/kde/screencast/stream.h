/*
    SPDX-FileCopyrightText: 2018-2020 Red Hat Inc
    SPDX-FileCopyrightText: 2020 Aleix Pol Gonzalez <aleixpol@kde.org>
    SPDX-FileContributor: Jan Grulich <jgrulich@redhat.com>
    SPDX-FileCopyrightText: 2026 CAZO

    SPDX-License-Identifier: LGPL-2.0-or-later
*/
#pragma once

#include "wayland/screencast_v1.h"

#include <QObject>
#include <QRegion>
#include <QTimer>

#include <chrono>
#include <memory>
#include <optional>

#include <pipewire/pipewire.h>
#include <spa/param/video/format-utils.h>

namespace KWin
{

class Cursor;
class PipeWireCore;
class ScreencastSource;

/* One PipeWire stream. The pictures go through shared memory. */
class ScreencastStream : public QObject
{
    Q_OBJECT

public:
    ScreencastStream(std::unique_ptr<ScreencastSource> source, std::shared_ptr<PipeWireCore> core, ScreencastV1Interface::CursorMode cursor, QObject *parent);
    ~ScreencastStream() override;

    bool start();
    void close();
    QString error() const;

Q_SIGNALS:
    void ready(quint32 nodeId);
    void closed();

private:
    void stateChanged(pw_stream_state state, const char *error);
    void formatChanged(const spa_pod *format);
    void addBuffer(pw_buffer *buffer);
    void removeBuffer(pw_buffer *buffer);

    void offerFormat(bool update);
    void schedule(const QRegion &damage);
    void record();
    QRegion drawCursor(QImage *image, Cursor *cursor);
    void describeCursor(spa_buffer *buffer, Cursor *cursor);
    void describeDamage(spa_buffer *buffer);

    std::shared_ptr<PipeWireCore> m_core;
    std::unique_ptr<ScreencastSource> m_source;
    const ScreencastV1Interface::CursorMode m_cursorMode;
    QString m_error;

    pw_stream *m_stream = nullptr;
    pw_stream_events m_events = {};
    spa_hook m_listener = {};
    spa_video_info_raw m_format = {};
    QSize m_size;
    quint32 m_node = 0;
    quint64 m_count = 0;
    bool m_closed = false;

    QRegion m_damage;
    QTimer m_later;
    std::optional<std::chrono::steady_clock::time_point> m_sent;

    QRect m_cursorRect;
    bool m_cursorShown = false;
    bool m_cursorChanged = true;
};

} // namespace KWin
