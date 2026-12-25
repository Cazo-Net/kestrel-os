#include "previews.h"

#include "picture.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QFile>
#include <QImage>
#include <QMimeType>
#include <QProcess>
#include <QSocketNotifier>
#include <QThread>
#include <QTimer>

#include <fcntl.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <unistd.h>

using namespace std::chrono_literals;

static const int ROOM = 64 * 1024;	// kB for pictures in memory
static const int MOST_WISHES = 300;
static const int MOST_MISSES = 5;
static const auto PATIENCE = 10s;	// for one file
static const auto REST = 20s;	// then a helper without work ends, and its memory is free again
static const qint64 LARGEST_FILE = 200'000'000;	// not for films, of which only small parts are read

QString Previews::program = QStringLiteral("/usr/lib/valcon-apps/valcon-picture");

/** One running valcon-picture. */
class Previews::Helper : public QObject
{
public:
	explicit Helper(Previews *owner)
		: QObject(owner), m_owner(owner)
	{
		m_clock.setSingleShot(true);
		connect(&m_clock, &QTimer::timeout, this, [this] {
			m_owner->lost(this);
		});
	}

	~Helper() override
	{
		m_process.disconnect(this);
		if (m_socket >= 0)
			close(m_socket);
		m_process.kill();
		m_process.waitForFinished(1000);
	}

	bool start()
	{
		int pair[2];
		QStringList command = sandbox(program);
		if (command.isEmpty() || socketpair(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC, 0, pair) < 0)
			return false;
		m_socket = pair[0];
		m_process.setChildProcessModifier([theirs = pair[1]] {
			dup2(theirs, STDIN_FILENO);
		});
		m_process.setStandardOutputFile(QProcess::nullDevice());
		m_process.setStandardErrorFile(QProcess::nullDevice());
		connect(&m_process, &QProcess::finished, this, [this] {
			m_owner->lost(this);
		});
		connect(&m_process, &QProcess::errorOccurred, this, [this](QProcess::ProcessError e) {
			if (e == QProcess::FailedToStart)
				m_owner->lost(this);
		}, Qt::QueuedConnection);
		const QString first = command.takeFirst();
		m_process.start(first, command, QIODevice::NotOpen);
		close(pair[1]);
		auto *news = new QSocketNotifier(m_socket, QSocketNotifier::Read, this);
		connect(news, &QSocketNotifier::activated, this, &Helper::receive);
		return true;
	}

	bool busy = false;
	Wish wish;

	bool give(const Wish &w)
	{
		const int file = ::open(QFile::encodeName(w.path).constData(), O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOCTTY);
		struct stat s;
		if (file < 0 || fstat(file, &s) || !S_ISREG(s.st_mode) || (!w.film && s.st_size > LARGEST_FILE)) {
			if (file >= 0)
				close(file);
			return false;
		}
		PictureWish ask = {++m_number, quint32(w.size), quint32(w.page), w.film};
		iovec part = {&ask, sizeof ask};
		alignas(cmsghdr) char room[CMSG_SPACE(sizeof file)] = {};
		msghdr m = {};
		m.msg_iov = &part;
		m.msg_iovlen = 1;
		m.msg_control = room;
		m.msg_controllen = sizeof room;
		cmsghdr *c = CMSG_FIRSTHDR(&m);
		c->cmsg_level = SOL_SOCKET;
		c->cmsg_type = SCM_RIGHTS;
		c->cmsg_len = CMSG_LEN(sizeof file);
		memcpy(CMSG_DATA(c), &file, sizeof file);
		const bool sent = sendmsg(m_socket, &m, MSG_NOSIGNAL | MSG_DONTWAIT) == sizeof ask;
		close(file);
		if (sent) {
			busy = true;
			wish = w;
			m_clock.start(PATIENCE);
		}
		return sent;
	}

	void rest()
	{
		busy = false;
		m_clock.start(REST);
	}

private:
	/** Whoever took over the helper can send anything, so nothing in the answer is believed. */
	void receive()
	{
		PictureReply reply;
		iovec part = {&reply, sizeof reply};
		alignas(cmsghdr) char room[CMSG_SPACE(sizeof(int))];
		msghdr m = {};
		m.msg_iov = &part;
		m.msg_iovlen = 1;
		m.msg_control = room;
		m.msg_controllen = sizeof room;
		const ssize_t got = recvmsg(m_socket, &m, MSG_DONTWAIT | MSG_CMSG_CLOEXEC);
		if (got < 0 && (errno == EAGAIN || errno == EINTR))
			return;
		int data = -1;
		const cmsghdr *c = got > 0 ? CMSG_FIRSTHDR(&m) : nullptr;
		if (c && c->cmsg_level == SOL_SOCKET && c->cmsg_type == SCM_RIGHTS && c->cmsg_len == CMSG_LEN(sizeof data))
			memcpy(&data, CMSG_DATA(c), sizeof data);
		Picture picture;
		const bool fits = got == sizeof reply && !(m.msg_flags & (MSG_TRUNC | MSG_CTRUNC)) && busy && reply.number == m_number;
		if (fits && data >= 0 && reply.width > 0 && reply.height > 0 && reply.width <= wish.size && reply.height <= wish.size) {
			QImage image(reply.width, reply.height, QImage::Format_ARGB32_Premultiplied);
			const qint64 bytes = image.sizeInBytes();
			// Read, and not mapped: the helper could cut the memory short while we look at it
			if (!image.isNull() && image.bytesPerLine() == reply.width * 4 && pread(data, image.bits(), bytes, 0) == bytes) {
				const auto *points = reinterpret_cast<const QRgb *>(image.constBits());
				const bool solid = std::all_of(points, points + image.width() * image.height(), [](QRgb p) {
					return qAlpha(p) == 255;
				});
				if (solid)
					image.reinterpretAsFormat(QImage::Format_RGB32);
				picture.pixmap = QPixmap::fromImage(std::move(image));
			}
			if (reply.fullWidth > 0 && reply.fullHeight > 0)
				picture.full = {reply.fullWidth, reply.fullHeight};
			picture.pages = std::max(0, reply.pages);
		}
		if (data >= 0)
			close(data);
		if (fits)
			m_owner->take(this, wish, picture);
		else
			m_owner->lost(this);
	}

	Previews *const m_owner;
	QProcess m_process;
	QTimer m_clock;
	int m_socket = -1;
	quint32 m_number = 0;
};

Previews::Previews()
	: m_pictures(ROOM)
{
}

Previews::~Previews() = default;

Previews &Previews::self()
{
	static Previews *const one = [] {
		auto *p = new Previews;
		p->setParent(QCoreApplication::instance());
		return p;
	}();
	return *one;
}

static bool isFilm(const KFileItem &item)
{
	const QString type = item.currentMimeType().name();
	return type.startsWith(QLatin1String("video/")) || type.startsWith(QLatin1String("audio/"));
}

/** Documents and books are ZIP archives that can have a picture of their first page or their cover inside. */
static bool hasCover(const QMimeType &type)
{
	static const QStringList kinds = {QStringLiteral("application/vnd.openxmlformats-officedocument."), QStringLiteral("application/vnd.oasis.opendocument."),
		QStringLiteral("application/vnd.apple."), QStringLiteral("application/epub+zip"), QStringLiteral("application/vnd.comicbook+zip"), QStringLiteral("application/x-cbz")};
	const QStringList names = QStringList(type.name()) + type.allAncestors();	// those with macros are a kind of the others
	return std::any_of(names.cbegin(), names.cend(), [](const QString &name) {
		return std::any_of(kinds.cbegin(), kinds.cend(), [&name](const QString &kind) {
			return name.startsWith(kind);
		});
	});
}

bool Previews::can(const KFileItem &item)
{
	if (item.isDir() || item.isSlow() || item.size() == 0)
		return false;
	bool local = false;
	item.mostLocalUrl(&local);
	const QString type = item.currentMimeType().name();
	return local && (type.startsWith(QLatin1String("image/")) || type == QLatin1String("application/pdf") || isFilm(item) || hasCover(item.currentMimeType()));
}

QStringList Previews::sandbox(const QString &program)
{
	const QString bwrap = QStringLiteral("/usr/bin/bwrap");
	if (!QFile::exists(bwrap) || !QFile::exists(program))
		return {};
	// bubblewrap stays visible inside as process 1, so it starts without the user's environment too.
	QStringList c = {QStringLiteral("/usr/bin/env"), QStringLiteral("-i"), bwrap, QStringLiteral("--unshare-all"), QStringLiteral("--die-with-parent"), QStringLiteral("--new-session"), QStringLiteral("--cap-drop"),
		QStringLiteral("ALL"), QStringLiteral("--clearenv"), QStringLiteral("--dev"), QStringLiteral("/dev"), QStringLiteral("--proc"), QStringLiteral("/proc"),
		QStringLiteral("--tmpfs"), QStringLiteral("/tmp")};
	const auto show = [&c](const QString &path, const QString &how = QStringLiteral("--ro-bind-try")) {
		c << how << path << path;
	};
	show(QStringLiteral("/usr"), QStringLiteral("--ro-bind"));
	show(QStringLiteral("/etc/fonts"));
	show(QStringLiteral("/var/cache/fontconfig"));
	if (!program.startsWith(QLatin1String("/usr/")))
		show(program);
	for (const char *link : {"bin", "sbin", "lib", "lib64"}) {
		const QString name = QString::fromLatin1(link);
		c << QStringLiteral("--symlink") << QStringLiteral("usr/") + name << QLatin1Char('/') + name;
	}
	const std::pair<const char *, const char *> settings[] = {{"PATH", "/usr/bin"}, {"HOME", "/tmp"}, {"LC_ALL", "C.UTF-8"}, {"QT_QPA_PLATFORM", "offscreen"}};
	for (const auto &[name, value] : settings)
		c << QStringLiteral("--setenv") << QString::fromLatin1(name) << QString::fromLatin1(value);
	c << QStringLiteral("--chdir") << QStringLiteral("/tmp") << QStringLiteral("--") << program;
	return c;
}

int Previews::running() const
{
	return int(m_helpers.size());
}

QString Previews::key(const KFileItem &item, int size, int page)
{
	return item.url().toString() + QLatin1Char('\n') + QString::number(item.time(KFileItem::ModificationTime).toMSecsSinceEpoch()) + QLatin1Char('\n')
		+ QString::number(item.size()) + QLatin1Char('\n') + QString::number(size) + QLatin1Char('\n') + QString::number(page);
}

const Previews::Picture *Previews::find(const KFileItem &item, int size, int page) const
{
	return m_pictures.object(key(item, size, page));
}

bool Previews::failed(const KFileItem &item, int size, int page) const
{
	return !can(item) || m_misses >= MOST_MISSES || m_none.contains(key(item, size, page));
}

QPixmap Previews::get(const KFileItem &item, int size, int page)
{
	size = std::min(size, PICTURE_LARGEST);
	const QString k = key(item, size, page);
	if (const Picture *there = m_pictures.object(k))
		return there->pixmap;
	if (m_none.contains(k) || m_misses >= MOST_MISSES || !can(item))
		return {};
	if (!m_waiting.contains(k)) {
		m_waiting.insert(k);
		m_wishes.append({item.url(), k, item.mostLocalUrl().toLocalFile(), size, page, isFilm(item)});
		if (m_wishes.size() > MOST_WISHES)
			m_waiting.remove(m_wishes.takeFirst().key);
		QMetaObject::invokeMethod(this, &Previews::next, Qt::QueuedConnection);
	}
	return {};
}

void Previews::forget()
{
	m_misses = 0;	// a few broken files in one folder must not cost the pictures in all others
	for (const Wish &w : std::as_const(m_wishes))
		m_waiting.remove(w.key);
	m_wishes.clear();
}

void Previews::next()
{
	while (!m_wishes.isEmpty()) {
		Helper *free = nullptr;
		for (Helper *h : std::as_const(m_helpers)) {
			if (!h->busy)
				free = h;
		}
		if (!free) {
			if (m_misses >= MOST_MISSES || m_helpers.size() >= std::clamp(QThread::idealThreadCount() - 1, 1, 2))
				return;
			free = new Helper(this);
			if (!free->start()) {
				delete free;
				m_misses = MOST_MISSES;	// it is not installed, and trying again changes nothing
				return;
			}
			m_helpers.append(free);
		}
		const Wish wish = m_wishes.takeLast();
		if (!free->give(wish)) {
			m_none.insert(wish.key);
			m_waiting.remove(wish.key);
		}
	}
}

void Previews::take(Helper *helper, const Wish &wish, const Picture &picture)
{
	m_misses = 0;
	m_waiting.remove(wish.key);
	if (m_none.size() > 20000)
		m_none.clear();
	if (picture.pixmap.isNull())
		m_none.insert(wish.key);
	else
		m_pictures.insert(wish.key, new Picture(picture), std::max(1, picture.pixmap.width() * picture.pixmap.height() / 256));
	const QUrl url = wish.url;
	helper->rest();
	next();
	Q_EMIT ready(url);
}

/** A helper crashed, takes too long, says something strange, or has had nothing to do for a while. */
void Previews::lost(Helper *helper)
{
	if (!m_helpers.removeOne(helper))
		return;
	helper->deleteLater();
	if (helper->busy) {
		++m_misses;
		m_none.insert(helper->wish.key);
		m_waiting.remove(helper->wish.key);
		Q_EMIT ready(helper->wish.url);
	}
	next();
}
