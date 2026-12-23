/* Makes small pictures of files for the file manager. Pictures and documents are what hostile
 * files attack most, so this runs in a sandbox without network, desktop or files. It gets
 * each file as an open descriptor, one after the other, and gives back nothing but points. */
#include "picture.h"

#include <QFile>
#include <QGuiApplication>
#include <QImageReader>
#include <QPainter>
#include <poppler-qt6.h>

#include <sys/mman.h>
#include <sys/resource.h>
#include <sys/socket.h>
#include <unistd.h>

#include <climits>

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

static QImage picture(QFile &file, int size, PictureReply &reply)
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
