/*
    SPDX-FileCopyrightText: 2018-2020 Red Hat Inc
    SPDX-FileCopyrightText: 2020 Aleix Pol Gonzalez <aleixpol@kde.org>
    SPDX-FileContributor: Jan Grulich <jgrulich@redhat.com>
    SPDX-FileCopyrightText: 2026 CAZO

    SPDX-License-Identifier: LGPL-2.0-or-later
*/
#include "stream.h"
#include "logging.h"
#include "pipewirecore.h"
#include "screencast.h"

#include "core/graphicsbufferview.h"
#include "core/shmgraphicsbufferallocator.h"
#include "cursor.h"
#include "main.h"

#include <KLocalizedString>

#include <QPainter>

#include <libdrm/drm_fourcc.h>
#include <spa/buffer/meta.h>
#include <spa/pod/builder.h>

namespace KWin
{

static constexpr QSize s_largestCursor(256, 256);
static constexpr int s_damageRects = 16;

namespace
{
struct SharedBuffer
{
    explicit SharedBuffer(GraphicsBuffer *buffer)
        : buffer(buffer)
        , view(buffer, GraphicsBuffer::Read | GraphicsBuffer::Write)
    {
    }

    GraphicsBufferRef buffer;
    GraphicsBufferView view;
};
}

ScreencastStream::ScreencastStream(std::unique_ptr<ScreencastSource> source, std::shared_ptr<PipeWireCore> core, ScreencastV1Interface::CursorMode cursor, QObject *parent)
    : QObject(parent)
    , m_core(std::move(core))
    , m_source(std::move(source))
    , m_cursorMode(cursor)
    , m_size(m_source->size())
{
    connect(m_source.get(), &ScreencastSource::frame, this, &ScreencastStream::schedule);
    connect(m_source.get(), &ScreencastSource::closed, this, &ScreencastStream::close);
    m_later.setSingleShot(true);
    connect(&m_later, &QTimer::timeout, this, &ScreencastStream::record);

    m_events.version = PW_VERSION_STREAM_EVENTS;
    m_events.state_changed = [](void *data, pw_stream_state, pw_stream_state state, const char *error) {
        static_cast<ScreencastStream *>(data)->stateChanged(state, error);
    };
    m_events.param_changed = [](void *data, uint32_t id, const spa_pod *param) {
        if (param && id == SPA_PARAM_Format) {
            static_cast<ScreencastStream *>(data)->formatChanged(param);
        }
    };
    m_events.add_buffer = [](void *data, pw_buffer *buffer) {
        static_cast<ScreencastStream *>(data)->addBuffer(buffer);
    };
    m_events.remove_buffer = [](void *data, pw_buffer *buffer) {
        static_cast<ScreencastStream *>(data)->removeBuffer(buffer);
    };
}

ScreencastStream::~ScreencastStream()
{
    m_closed = true;
    if (m_stream) {
        pw_stream_destroy(m_stream);
    }
}

QString ScreencastStream::error() const
{
    return m_error;
}

bool ScreencastStream::start()
{
    if (!m_core->m_error.isEmpty()) {
        m_error = m_core->m_error;
        return false;
    }
    connect(m_core.get(), &PipeWireCore::pipewireFailed, this, &ScreencastStream::close);

    m_stream = pw_stream_new(m_core->pwCore, QByteArray("kwin-screencast-" + objectName().toUtf8()).constData(), nullptr);
    if (m_stream) {
        pw_stream_add_listener(m_stream, &m_listener, &m_events, this);
        offerFormat(false);
    }
    if (!m_error.isEmpty() || !m_stream) {
        m_error = i18n("Failed to create PipeWire stream");
        return false;
    }

    if (m_cursorMode != ScreencastV1Interface::Hidden) {
        connect(Cursors::self(), &Cursors::currentCursorChanged, this, [this] {
            m_cursorChanged = true;
        });
        connect(Cursors::self(), &Cursors::positionChanged, this, [this] {
            if (m_cursorShown || m_source->includesCursor(Cursors::self()->currentCursor())) {
                schedule({});
            }
        });
    }
    return true;
}

void ScreencastStream::close()
{
    if (m_closed) {
        return;
    }
    m_closed = true;
    m_later.stop();
    m_source->pause();
    Q_EMIT closed();
}

void ScreencastStream::stateChanged(pw_stream_state state, const char *error)
{
    if (m_closed) {
        return;
    }
    switch (state) {
    case PW_STREAM_STATE_ERROR:
        qCWarning(KWIN_SCREENCAST) << objectName() << "Stream error:" << error;
        break;
    case PW_STREAM_STATE_PAUSED:
        if (!m_node) {
            m_node = pw_stream_get_node_id(m_stream);
            Q_EMIT ready(m_node);
        }
        m_later.stop();
        m_damage = QRegion();
        m_source->pause();
        break;
    case PW_STREAM_STATE_STREAMING:
        m_sent.reset();
        m_cursorChanged = true;
        m_source->resume();
        break;
    case PW_STREAM_STATE_UNCONNECTED:
        close();
        break;
    case PW_STREAM_STATE_CONNECTING:
        break;
    }
}

/* Says which pictures there are. It starts the stream, or updates it when a window has a new size. */
void ScreencastStream::offerFormat(bool update)
{
    char memory[1024];
    spa_pod_builder builder = SPA_POD_BUILDER_INIT(memory, sizeof(memory));
    const spa_rectangle size = SPA_RECTANGLE(uint32_t(m_size.width()), uint32_t(m_size.height()));
    const spa_fraction variable = SPA_FRACTION(0, 1);
    const spa_fraction slowest = SPA_FRACTION(1, 1);
    const spa_fraction fastest = SPA_FRACTION(std::max(m_source->refreshRate() / 1000, 1u), 1);
    const spa_pod *params[] = {static_cast<spa_pod *>(spa_pod_builder_add_object(&builder,
        SPA_TYPE_OBJECT_Format, SPA_PARAM_EnumFormat,
        SPA_FORMAT_mediaType, SPA_POD_Id(SPA_MEDIA_TYPE_video),
        SPA_FORMAT_mediaSubtype, SPA_POD_Id(SPA_MEDIA_SUBTYPE_raw),
        SPA_FORMAT_VIDEO_format, SPA_POD_CHOICE_ENUM_Id(3, SPA_VIDEO_FORMAT_BGRA, SPA_VIDEO_FORMAT_BGRA, SPA_VIDEO_FORMAT_BGRx),
        SPA_FORMAT_VIDEO_size, SPA_POD_Rectangle(&size),
        SPA_FORMAT_VIDEO_framerate, SPA_POD_Fraction(&variable),
        SPA_FORMAT_VIDEO_maxFramerate, SPA_POD_CHOICE_RANGE_Fraction(&fastest, &slowest, &fastest)))};

    if (update) {
        pw_stream_update_params(m_stream, params, 1);
    } else if (pw_stream_connect(m_stream, PW_DIRECTION_OUTPUT, SPA_ID_INVALID, pw_stream_flags(PW_STREAM_FLAG_DRIVER | PW_STREAM_FLAG_ALLOC_BUFFERS), params, 1) != 0) {
        m_error = QStringLiteral("connect");
    }
}

void ScreencastStream::formatChanged(const spa_pod *format)
{
    if (m_closed) {
        return;
    }
    spa_format_video_raw_parse(format, &m_format);
    const int stride = m_format.size.width * 4;
    const int cursor = sizeof(spa_meta_cursor) + sizeof(spa_meta_bitmap) + s_largestCursor.width() * s_largestCursor.height() * 4;

    char memory[1024];
    spa_pod_builder builder = SPA_POD_BUILDER_INIT(memory, sizeof(memory));
    const spa_pod *params[] = {
        static_cast<spa_pod *>(spa_pod_builder_add_object(&builder, SPA_TYPE_OBJECT_ParamBuffers, SPA_PARAM_Buffers,
            SPA_PARAM_BUFFERS_buffers, SPA_POD_CHOICE_RANGE_Int(3, 2, 4),
            SPA_PARAM_BUFFERS_dataType, SPA_POD_CHOICE_FLAGS_Int(1 << SPA_DATA_MemFd),
            SPA_PARAM_BUFFERS_blocks, SPA_POD_Int(1),
            SPA_PARAM_BUFFERS_size, SPA_POD_Int(stride * int(m_format.size.height)),
            SPA_PARAM_BUFFERS_stride, SPA_POD_Int(stride),
            SPA_PARAM_BUFFERS_align, SPA_POD_Int(16))),
        static_cast<spa_pod *>(spa_pod_builder_add_object(&builder, SPA_TYPE_OBJECT_ParamMeta, SPA_PARAM_Meta,
            SPA_PARAM_META_type, SPA_POD_Id(SPA_META_Cursor),
            SPA_PARAM_META_size, SPA_POD_Int(cursor))),
        static_cast<spa_pod *>(spa_pod_builder_add_object(&builder, SPA_TYPE_OBJECT_ParamMeta, SPA_PARAM_Meta,
            SPA_PARAM_META_type, SPA_POD_Id(SPA_META_VideoDamage),
            SPA_PARAM_META_size, SPA_POD_CHOICE_RANGE_Int(int(sizeof(spa_meta_region)) * s_damageRects, int(sizeof(spa_meta_region)), int(sizeof(spa_meta_region)) * s_damageRects))),
        static_cast<spa_pod *>(spa_pod_builder_add_object(&builder, SPA_TYPE_OBJECT_ParamMeta, SPA_PARAM_Meta,
            SPA_PARAM_META_type, SPA_POD_Id(SPA_META_Header),
            SPA_PARAM_META_size, SPA_POD_Int(sizeof(spa_meta_header)))),
    };
    pw_stream_update_params(m_stream, params, std::size(params));
}

void ScreencastStream::addBuffer(pw_buffer *buffer)
{
    spa_data &data = buffer->buffer->datas[0];
    if (m_closed || !(data.type & (1 << SPA_DATA_MemFd))) {
        return;
    }
    GraphicsBuffer *memory = ShmGraphicsBufferAllocator().allocate(GraphicsBufferOptions{
        .size = QSize(m_format.size.width, m_format.size.height),
        .format = m_format.format == SPA_VIDEO_FORMAT_BGRx ? uint32_t(DRM_FORMAT_XRGB8888) : uint32_t(DRM_FORMAT_ARGB8888),
        .software = true,
    });
    if (!memory) {
        return;
    }
    auto shared = std::make_unique<SharedBuffer>(memory);
    memory->drop(); // the reference in it keeps it
    if (shared->view.isNull()) {
        return;
    }
    const ShmAttributes *attributes = memory->shmAttributes();
    data.type = SPA_DATA_MemFd;
    data.flags = SPA_DATA_FLAG_READWRITE;
    data.fd = attributes->fd.get();
    data.mapoffset = 0;
    data.maxsize = attributes->stride * attributes->size.height();
    data.data = nullptr;
    data.chunk->offset = 0;
    data.chunk->size = data.maxsize;
    data.chunk->stride = attributes->stride;
    data.chunk->flags = SPA_CHUNK_FLAG_NONE;
    buffer->user_data = shared.release();
}

void ScreencastStream::removeBuffer(pw_buffer *buffer)
{
    delete static_cast<SharedBuffer *>(buffer->user_data);
    buffer->user_data = nullptr;
}

void ScreencastStream::schedule(const QRegion &damage)
{
    if (m_closed || pw_stream_get_state(m_stream, nullptr) != PW_STREAM_STATE_STREAMING) {
        return;
    }
    m_damage += damage;
    if (m_later.isActive()) {
        return;
    }
    if (m_format.max_framerate.num && m_sent) {
        const std::chrono::milliseconds pause(1000 * m_format.max_framerate.denom / m_format.max_framerate.num);
        const auto passed = std::chrono::duration_cast<std::chrono::milliseconds>(std::chrono::steady_clock::now() - *m_sent);
        if (passed < pause) {
            m_later.start(pause - passed);
            return;
        }
    }
    record();
}

void ScreencastStream::record()
{
    if (m_closed) {
        return;
    }
    pw_buffer *buffer = pw_stream_dequeue_buffer(m_stream);
    if (!buffer) {
        // The other side still reads them all. Without another try the last change before a pause would never arrive.
        m_later.start(std::chrono::milliseconds(20));
        return;
    }
    spa_buffer *spaBuffer = buffer->buffer;
    auto header = static_cast<spa_meta_header *>(spa_buffer_find_meta_data(spaBuffer, SPA_META_Header, sizeof(spa_meta_header)));
    auto shared = static_cast<SharedBuffer *>(buffer->user_data);
    if (!shared) {
        if (header) {
            header->flags = SPA_META_HEADER_FLAG_CORRUPTED;
        }
        pw_stream_queue_buffer(m_stream, buffer);
        return;
    }

    Cursor *cursor = Cursors::self()->currentCursor();
    // Also when only the pointer moved: KDE's recorder leaves out a buffer that has no picture.
    m_source->render(shared->view.image());
    if (m_cursorMode == ScreencastV1Interface::Embedded) {
        m_damage += drawCursor(shared->view.image(), cursor);
    } else if (m_cursorMode == ScreencastV1Interface::Metadata) {
        describeCursor(spaBuffer, cursor);
    }
    describeDamage(spaBuffer);
    if (header) {
        header->flags = 0;
        header->dts_offset = 0;
        header->seq = m_count++;
        header->pts = std::chrono::nanoseconds(std::chrono::steady_clock::now().time_since_epoch()).count();
    }
    pw_stream_queue_buffer(m_stream, buffer);
    m_sent = std::chrono::steady_clock::now();
    m_damage = QRegion();

    if (const QSize size = m_source->size(); size != m_size) {
        m_size = size;
        offerFormat(true);
    }
}

QRegion ScreencastStream::drawCursor(QImage *image, Cursor *cursor)
{
    const QRect before = m_cursorRect;
    m_cursorShown = m_source->includesCursor(cursor);
    m_cursorRect = QRect();
    if (m_cursorShown) {
        const qreal scale = m_source->scale();
        const QRectF place(QPointF(cursor->geometry().topLeft() - m_source->origin()) * scale, QSizeF(cursor->geometry().size()) * scale);
        QPainter painter(image);
        painter.setRenderHint(QPainter::SmoothPixmapTransform);
        painter.drawImage(place, kwinApp()->cursorImage().image());
        m_cursorRect = place.toAlignedRect() & image->rect();
    }
    return QRegion(before) + m_cursorRect;
}

void ScreencastStream::describeCursor(spa_buffer *buffer, Cursor *cursor)
{
    auto meta = static_cast<spa_meta_cursor *>(spa_buffer_find_meta_data(buffer, SPA_META_Cursor, sizeof(spa_meta_cursor)));
    if (!meta) {
        return;
    }
    m_cursorShown = m_source->includesCursor(cursor);
    if (!m_cursorShown) {
        meta->id = 0;
        return;
    }
    const qreal scale = m_source->scale();
    const QPointF position = (cursor->pos() - m_source->origin()) * scale;
    meta->id = 1;
    meta->position.x = position.x();
    meta->position.y = position.y();
    meta->hotspot.x = cursor->hotspot().x() * scale;
    meta->hotspot.y = cursor->hotspot().y() * scale;
    meta->bitmap_offset = 0;
    if (!m_cursorChanged) {
        return;
    }
    m_cursorChanged = false;

    const QSize wanted = (cursor->rect().size() * scale).toSize();
    const QSize size = wanted.boundedTo(s_largestCursor);
    meta->bitmap_offset = sizeof(spa_meta_cursor);
    auto bitmap = SPA_MEMBER(meta, meta->bitmap_offset, spa_meta_bitmap);
    bitmap->format = SPA_VIDEO_FORMAT_RGBA;
    bitmap->offset = sizeof(spa_meta_bitmap);
    bitmap->size.width = size.width();
    bitmap->size.height = size.height();
    bitmap->stride = size.width() * 4;
    QImage image(SPA_MEMBER(bitmap, bitmap->offset, uint8_t), size.width(), size.height(), bitmap->stride, QImage::Format_RGBA8888_Premultiplied);
    image.fill(Qt::transparent);
    const QImage shape = kwinApp()->cursorImage().image();
    if (!shape.isNull()) {
        QPainter painter(&image);
        painter.drawImage(QRect(QPoint(), wanted), shape);
    }
}

void ScreencastStream::describeDamage(spa_buffer *buffer)
{
    spa_meta *meta = spa_buffer_find_meta(buffer, SPA_META_VideoDamage);
    if (!meta) {
        return;
    }
    if (m_damage.rectCount() >= s_damageRects) {
        m_damage = m_damage.boundingRect();
    }
    auto entry = static_cast<spa_meta_region *>(spa_meta_first(meta));
    for (const QRect &rect : std::as_const(m_damage)) {
        if (spa_meta_check(entry, meta)) {
            entry->region = SPA_REGION(rect.x(), rect.y(), uint32_t(rect.width()), uint32_t(rect.height()));
            entry++;
        }
    }
    if (spa_meta_check(entry, meta)) {
        entry->region = SPA_REGION(0, 0, 0, 0);
    }
}

} // namespace KWin

#include "moc_stream.cpp"
