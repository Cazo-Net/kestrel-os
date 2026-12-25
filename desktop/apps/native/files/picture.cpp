/* Makes small pictures of files for the file manager. Pictures and documents are what hostile
 * files attack most, so this runs in a sandbox without network, desktop or files. It gets
 * each file as an open descriptor, one after the other, and gives back nothing but points. */
#include "picture.h"

#include <KZip>
#include <QBuffer>
#include <QCollator>
#include <QDir>
#include <QFile>
#include <QGuiApplication>
#include <QImageReader>
#include <QPainter>
#include <QUrl>
#include <QXmlStreamReader>
#include <poppler-qt6.h>

extern "C" {
#include <libavcodec/avcodec.h>
#include <libavformat/avformat.h>
#include <libavutil/display.h>
#include <libswscale/swscale.h>
}

#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <unistd.h>

#include <climits>
#include <cmath>
#include <memory>

static QImage document(QFile &file, int size, int number, PictureReply &reply)
{
	const std::unique_ptr<Poppler::Document> d = Poppler::Document::load(&file);
	if (!d || d->isLocked())
		return {};
	reply.pages = d->numPages();
	const std::unique_ptr<Poppler::Page> page = number < reply.pages ? d->page(number) : nullptr;
	if (!page)
		return {};
	d->setRenderHint(Poppler::Document::Antialiasing);
	d->setRenderHint(Poppler::Document::TextAntialiasing);
	const QSizeF points = page->pageSizeF();
	const double longer = std::max(points.width(), points.height());
	if (!(longer > 0) || std::min(points.width(), points.height()) < longer / 1000)
		return {};
	const double dpi = 72 * size / longer;
	return page->renderToImage(dpi, dpi);
}

static QImage picture(QIODevice &file, int size, PictureReply &reply)
{
	QImageReader reader(&file);
	reader.setDecideFormatFromContent(true);
	reader.setAutoTransform(true);
	const QSize full = reader.size();
	const bool drawing = reader.format().startsWith("svg");	// can be made larger without loss
	if (full.isValid()) {
		if (full.isEmpty())
			return {};
		if (!drawing) {
			const bool turned = reader.transformation() & QImageIOHandler::TransformationRotate90;
			reply.fullWidth = turned ? full.height() : full.width();
			reply.fullHeight = turned ? full.width() : full.height();
		}
		if (drawing || full.width() > size || full.height() > size)
			reader.setScaledSize(full.scaled(size, size, Qt::KeepAspectRatio).expandedTo({1, 1}));
	}
	QImage image = reader.read();
	if (image.width() > size || image.height() > size)
		image = image.scaled(size, size, Qt::KeepAspectRatio, Qt::SmoothTransformation);
	return image;
}

/** A file in an archive, up to a size that a page has. An archive can say anything about how large its files get. */
static QByteArray unpack(const KArchiveDirectory *in, const QString &path)
{
	constexpr qint64 MOST = 64'000'000;
	const KArchiveFile *file = in->file(path);
	const std::unique_ptr<QIODevice> data(file ? file->createDevice() : nullptr);
	return data ? data->read(MOST) : QByteArray();
}

/** Where the cover of a book is. Its list of contents says so, in one of two ways. */
static QString cover(const KArchiveDirectory *in)
{
	QString list, chosen, byName;
	for (QXmlStreamReader xml(unpack(in, QStringLiteral("META-INF/container.xml"))); list.isEmpty() && !xml.atEnd();) {
		if (xml.readNext() == QXmlStreamReader::StartElement)
			list = xml.attributes().value(QLatin1String("full-path")).toString();
	}
	QHash<QString, QString> files;
	for (QXmlStreamReader xml(unpack(in, list)); !xml.atEnd();) {
		if (xml.readNext() != QXmlStreamReader::StartElement)
			continue;
		const QXmlStreamAttributes a = xml.attributes();
		if (xml.name() == QLatin1String("meta") && a.value(QLatin1String("name")) == QLatin1String("cover"))
			byName = a.value(QLatin1String("content")).toString();
		if (xml.name() != QLatin1String("item"))
			continue;
		const QString file = a.value(QLatin1String("href")).toString();
		files.insert(a.value(QLatin1String("id")).toString(), file);
		if (a.value(QLatin1String("properties")).toString().split(QLatin1Char(' ')).contains(QLatin1String("cover-image")))
			chosen = file;
	}
	if (chosen.isEmpty())
		chosen = files.value(byName);
	return chosen.isEmpty() ? QString() : QDir::cleanPath(list.left(list.lastIndexOf(QLatin1Char('/')) + 1) + QUrl::fromPercentEncoding(chosen.toUtf8()));
}

/** The first page of a comic, which is nothing but pictures with numbers. */
static void firstPage(const KArchiveDirectory *in, const QString &above, int depth, const QCollator &order, QString &first)
{
	for (const QString &name : in->entries()) {
		const KArchiveEntry *entry = in->entry(name);
		const QString path = above + name;
		if (entry->isDirectory()) {
			if (depth < 8 && name != QLatin1String("__MACOSX"))
				firstPage(static_cast<const KArchiveDirectory *>(entry), path + QLatin1Char('/'), depth + 1, order, first);
		} else if (!name.startsWith(QLatin1Char('.')) && QImageReader::supportedImageFormats().contains(name.mid(name.lastIndexOf(QLatin1Char('.')) + 1).toLower().toLatin1())
				   && (first.isEmpty() || order.compare(path, first) < 0)) {
			first = path;
		}
	}
}

/** The picture that an office document, a book or a comic has of itself. */
static QImage inside(QFile &file, int size, PictureReply &reply)
{
	KZip zip(&file);
	if (!zip.open(QIODevice::ReadOnly))
		return {};
	const KArchiveDirectory *all = zip.directory();
	QByteArray data;
	if (all->entry(QStringLiteral("META-INF/container.xml"))) {
		data = unpack(all, cover(all));
	} else {
		for (const char *path : {"docProps/thumbnail.jpeg", "docProps/thumbnail.jpg", "docProps/thumbnail.png", "Thumbnails/thumbnail.png", "preview.jpg", "QuickLook/Thumbnail.jpg"}) {
			if (data = unpack(all, QString::fromLatin1(path)); !data.isEmpty())
				break;
		}
		if (data.isEmpty() && !all->entry(QStringLiteral("[Content_Types].xml")) && !all->entry(QStringLiteral("mimetype"))) {	// or the first picture in a document would look like its first page
			QCollator order(QLocale(QLocale::English));
			order.setNumericMode(true);
			QString first;
			firstPage(all, {}, 0, order, first);
			data = unpack(all, first);
		}
	}
	QBuffer buffer(&data);
	buffer.open(QIODevice::ReadOnly);
	const QImage image = data.isEmpty() ? QImage() : picture(buffer, size, reply);
	reply.fullWidth = reply.fullHeight = 0;	// this is not the size of the document
	return image;
}

/** The first picture that this stream shows from here on. What comes before a whole picture only says what changes. */
static std::shared_ptr<AVFrame> frame(AVFormatContext *film, int stream, AVCodecContext *decoder, bool whole)
{
	const std::shared_ptr<AVPacket> packet(av_packet_alloc(), [](AVPacket *p) { av_packet_free(&p); });
	std::shared_ptr<AVFrame> found(av_frame_alloc(), [](AVFrame *f) { av_frame_free(&f); });
	for (int left = 2000; packet && found && left > 0; --left) {
		const bool more = av_read_frame(film, packet.get()) >= 0;
		if (!more || (packet->stream_index == stream && (!whole || packet->flags & AV_PKT_FLAG_KEY))) {
			whole = false;
			avcodec_send_packet(decoder, more ? packet.get() : nullptr);
			if (avcodec_receive_frame(decoder, found.get()) >= 0)
				return found;
		}
		if (!more)
			break;
		av_packet_unref(packet.get());
	}
	return {};
}

/** A picture out of a film, a tenth into it because many begin black, or the cover of a song. */
static QImage film(QFile &file, int size, PictureReply &reply)
{
	const auto read = [](void *from, std::uint8_t *to, int most) {
		const qint64 n = static_cast<QFile *>(from)->read(reinterpret_cast<char *>(to), most);
		return n > 0 ? int(n) : n ? AVERROR(EIO) : AVERROR_EOF;
	};
	const auto seek = [](void *in, std::int64_t to, int how) -> std::int64_t {
		QFile &f = *static_cast<QFile *>(in);
		if (how & AVSEEK_SIZE)
			return f.size();
		to += (how & 3) == SEEK_CUR ? f.pos() : (how & 3) == SEEK_END ? f.size() : 0;
		return to >= 0 && f.seek(to) ? to : AVERROR(EINVAL);
	};
	constexpr int ROOM = 65536;
	const std::shared_ptr<AVIOContext> io(avio_alloc_context(static_cast<unsigned char *>(av_malloc(ROOM)), ROOM, 0, &file, read, nullptr, seek), [](AVIOContext *c) {
		if (c)
			av_freep(&c->buffer);
		avio_context_free(&c);
	});
	AVFormatContext *opened = avformat_alloc_context();
	if (!io || !opened)
		return {};
	opened->pb = io.get();
	opened->max_analyze_duration = 3 * AV_TIME_BASE;
	// Real films and songs only. Other kinds are lists of further files.
	opened->format_whitelist = av_strdup("mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,asf,flv,mpeg,mpegts,mpegvideo,m4v,ogg,mp3,flac,wav,aiff,rm,ape,wv");
	if (avformat_open_input(&opened, nullptr, nullptr, nullptr) < 0)	// frees it then
		return {};
	const std::shared_ptr<AVFormatContext> film(opened, [](AVFormatContext *f) { avformat_close_input(&f); });
	const AVCodec *codec = nullptr;
	const int number = avformat_find_stream_info(film.get(), nullptr) < 0 ? -1 : av_find_best_stream(film.get(), AVMEDIA_TYPE_VIDEO, -1, -1, &codec, 0);
	if (number < 0 || !codec)
		return {};
	AVStream *stream = film->streams[number];
	const std::shared_ptr<AVCodecContext> decoder(avcodec_alloc_context3(codec), [](AVCodecContext *c) { avcodec_free_context(&c); });
	if (!decoder || avcodec_parameters_to_context(decoder.get(), stream->codecpar) < 0)
		return {};
	decoder->max_pixels = 8192 * 8192;
	decoder->thread_count = 2;
	decoder->thread_type = FF_THREAD_SLICE;	// with the other type, the first picture comes late
	if (avcodec_open2(decoder.get(), codec, nullptr) < 0)
		return {};
	const bool cover = stream->disposition & AV_DISPOSITION_ATTACHED_PIC;
	std::shared_ptr<AVFrame> f;
	if (cover) {
		f.reset(av_frame_alloc(), [](AVFrame *a) { av_frame_free(&a); });
		if (!f || avcodec_send_packet(decoder.get(), &stream->attached_pic) < 0 || avcodec_send_packet(decoder.get(), nullptr) < 0
			|| avcodec_receive_frame(decoder.get(), f.get()) < 0)
			return {};
	} else {
		if (film->duration > 0 && av_seek_frame(film.get(), -1, std::max<std::int64_t>(film->start_time, 0) + film->duration / 10, AVSEEK_FLAG_BACKWARD) >= 0)
			f = frame(film.get(), number, decoder.get(), true);
		if (!f) {	// it can't be read from there
			avcodec_flush_buffers(decoder.get());
			// The kinds without an index (recordings of television) find their first picture only from the first byte
			if ((film->iformat->flags & AVFMT_NO_BYTE_SEEK) || av_seek_frame(film.get(), -1, 0, AVSEEK_FLAG_BYTE) < 0)
				av_seek_frame(film.get(), -1, std::max<std::int64_t>(film->start_time, 0), AVSEEK_FLAG_BACKWARD);
			f = frame(film.get(), number, decoder.get(), false);
		}
	}
	if (!f || f->width <= 0 || f->height <= 0)
		return {};

	const AVRational points = av_guess_sample_aspect_ratio(film.get(), stream, f.get());	// they aren't square in some films
	const double wide = points.num > 0 && points.den > 0 ? std::clamp(av_q2d(points), .1, 10.) : 1;
	QSize to = QSizeF(f->width * wide, f->height).toSize();
	if (to.width() > size || to.height() > size)
		to.scale(size, size, Qt::KeepAspectRatio);
	to = to.expandedTo({1, 1});
	QImage image(to, QImage::Format_RGB32);
	const std::shared_ptr<SwsContext> scale(sws_getContext(f->width, f->height, AVPixelFormat(f->format), to.width(), to.height(), AV_PIX_FMT_BGRA, SWS_AREA,
		nullptr, nullptr, nullptr), sws_freeContext);
	if (image.isNull() || !scale)
		return {};
	std::uint8_t *lines[] = {image.bits()};
	const int step[] = {int(image.bytesPerLine())};
	if (sws_scale(scale.get(), f->data, f->linesize, 0, f->height, lines, step) != to.height())
		return {};
	reply.fullWidth = f->width;
	reply.fullHeight = f->height;
	const AVPacketSideData *held = av_packet_side_data_get(stream->codecpar->coded_side_data, stream->codecpar->nb_coded_side_data, AV_PKT_DATA_DISPLAYMATRIX);
	if (held && held->size >= 9 * sizeof(std::int32_t)) {	// how a phone was held
		const double turned = -av_display_rotation_get(reinterpret_cast<const std::int32_t *>(held->data));
		if (std::isfinite(turned) && qRound(turned / 90) % 4) {
			image = image.transformed(QTransform().rotate(qRound(turned / 90) * 90));
			if (qRound(turned / 90) % 2)
				std::swap(reply.fullWidth, reply.fullHeight);
		}
	}
	if (cover)
		reply.fullWidth = reply.fullHeight = 0;	// a song has no size in points
	return image;
}

/** Take the next wish. Returns the file, or -1 when nobody wants anything any more. */
static int next(int socket, PictureWish &wish)
{
	iovec part = {&wish, sizeof wish};
	alignas(cmsghdr) char room[CMSG_SPACE(sizeof(int))];
	msghdr m = {};
	m.msg_iov = &part;
	m.msg_iovlen = 1;
	m.msg_control = room;
	m.msg_controllen = sizeof room;
	if (recvmsg(socket, &m, MSG_CMSG_CLOEXEC) != sizeof wish)
		return -1;
	const cmsghdr *c = CMSG_FIRSTHDR(&m);
	if (!c || c->cmsg_type != SCM_RIGHTS || c->cmsg_len != CMSG_LEN(sizeof(int)))
		return -1;
	int fd;
	memcpy(&fd, CMSG_DATA(c), sizeof fd);
	return fd;
}

static bool answer(int socket, PictureReply reply, const QImage &image)
{
	iovec part = {&reply, sizeof reply};
	alignas(cmsghdr) char room[CMSG_SPACE(sizeof(int))] = {};
	msghdr m = {};
	m.msg_iov = &part;
	m.msg_iovlen = 1;
	int fd = -1;
	if (!image.isNull()) {
		fd = memfd_create("picture", MFD_CLOEXEC);
		for (int y = 0; fd >= 0 && y < image.height(); ++y) {
			if (write(fd, image.constScanLine(y), size_t(image.width()) * 4) != qint64(image.width()) * 4) {
				close(fd);
				fd = -1;
			}
		}
	}
	if (fd >= 0) {
		reply.width = image.width();
		reply.height = image.height();
		m.msg_control = room;
		m.msg_controllen = sizeof room;
		cmsghdr *c = CMSG_FIRSTHDR(&m);
		c->cmsg_level = SOL_SOCKET;
		c->cmsg_type = SCM_RIGHTS;
		c->cmsg_len = CMSG_LEN(sizeof fd);
		memcpy(CMSG_DATA(c), &fd, sizeof fd);
	}
	const bool sent = sendmsg(socket, &m, MSG_NOSIGNAL) == sizeof reply;
	if (fd >= 0)
		close(fd);
	return sent;
}

int main(int argc, char **argv)
{
	const rlimit memory = {2'000'000'000, 2'000'000'000}, nothing = {0, 0};
	setrlimit(RLIMIT_AS, &memory);
	setrlimit(RLIMIT_CORE, &nothing);
	setrlimit(RLIMIT_FSIZE, &memory);
	QGuiApplication app(argc, argv);
	QImageReader::setAllocationLimit(800);	// MB
	av_log_set_level(AV_LOG_QUIET);
	Poppler::setDebugErrorFunction([](const QString &, const QVariant &) { }, {});

	PictureWish wish;
	for (int fd; (fd = next(STDIN_FILENO, wish)) >= 0;) {
		PictureReply reply = {};
		reply.number = wish.number;
		const int size = std::clamp<int>(wish.size, 16, PICTURE_LARGEST);
		QImage image;
		{
			QFile file;
			if (file.open(fd, QIODevice::ReadOnly, QFileDevice::AutoCloseHandle)) {
				if (wish.film)
					image = film(file, size, reply);
				else if (file.peek(4) == "PK\3\4")
					image = inside(file, size, reply);
				else
					image = file.peek(1024).contains("%PDF-") ? document(file, size, int(std::min<std::uint32_t>(wish.page, INT_MAX)), reply) : picture(file, size, reply);
			}
		}
		if (!image.isNull())
			image = std::move(image).convertToFormat(QImage::Format_ARGB32_Premultiplied);
		if (!answer(STDIN_FILENO, reply, image))
			break;
	}
	return 0;
}
