#include "facts.h"

#include "look.h"

#include <QCryptographicHash>
#include <QFile>
#include <QMimeDatabase>
#include <QRegularExpression>
#include <QStringDecoder>
#include <QUrl>

#include <fcntl.h>
#include <sys/stat.h>
#include <sys/xattr.h>
#include <unistd.h>

namespace Facts
{
/** What kind of program begins like this. */
static QString program(const QByteArray &head)
{
	const auto begins = [&head](QByteArrayView bytes) {
		return head.startsWith(bytes);
	};
	if (begins("\x7F" "ELF"))
		return QStringLiteral("a program for Linux");
	if (begins("MZ"))
		return QStringLiteral("a program for Windows");
	if (begins("\xCF\xFA\xED\xFE") || begins("\xCE\xFA\xED\xFE"))
		return QStringLiteral("a program for macOS");
	if (begins("#!"))
		return QStringLiteral("a script, which runs like a program");
	if (begins(QByteArrayView("\x4C\0\0\0\x01\x14\x02\0", 8)))
		return QStringLiteral("a shortcut for Windows, which can run any command");
	if (head.left(1024).trimmed().startsWith("[Desktop Entry]"))
		return QStringLiteral("a starter, which can run any command");
	return {};
}

/** Whether people expect that a file with such a name runs. */
static bool runs(const QMimeType &type)
{
	static const QStringList programs = {QStringLiteral("application/x-executable"), QStringLiteral("application/x-sharedlib"), QStringLiteral("application/x-desktop"),
		QStringLiteral("application/vnd.microsoft.portable-executable"), QStringLiteral("application/x-ms-dos-executable"), QStringLiteral("application/x-msdownload"),
		QStringLiteral("application/x-msi"), QStringLiteral("application/x-ms-shortcut"), QStringLiteral("application/x-bat"), QStringLiteral("application/x-msdos-program"),
		QStringLiteral("application/vnd.appimage")};
	return std::any_of(programs.cbegin(), programs.cend(), [&type](const QString &p) {
		return type.name() == p || type.inherits(p);
	});
}

/** Whether people open such files without a second thought. */
static bool trusted(const QMimeType &type)
{
	const QString name = type.name();
	for (const char *begin : {"image/", "audio/", "video/", "application/pdf", "application/msword", "application/vnd.ms-", "application/vnd.openxmlformats", "application/vnd.oasis", "application/rtf", "text/plain", "text/csv"}) {
		if (name.startsWith(QLatin1String(begin)))
			return true;
	}
	return false;
}

QStringList oddities(const QString &name, const QByteArray &head)
{
	static const QMimeDatabase types;
	QStringList odd;
	if (::Look::shown(name) != name)
		odd += QStringLiteral("The name has hidden characters in it, which can change how it reads. They are shown as %1.").arg(QChar::ReplacementCharacter);

	const QMimeType type = types.mimeTypeForFile(name, QMimeDatabase::MatchExtension);
	const QString is = program(head);
	const qsizetype dot = name.lastIndexOf(QLatin1Char('.'));
	const QString ending = dot > 0 ? ::Look::plain(name.mid(dot), 12) : QString();
	if (!is.isEmpty() && !type.isDefault() && !runs(type)) {
		odd += QStringLiteral("The name says “%1”, but this is %2.").arg(type.comment(), is);
	} else if (dot > 0 && (runs(type) || !is.isEmpty())) {
		const QString before = name.left(dot).trimmed();
		if (before.contains(QLatin1Char('.')) && trusted(types.mimeTypeForFile(before, QMimeDatabase::MatchExtension)))
			odd += QStringLiteral("There is “%1” in the name, but it ends in “%2”. This is %3.")
					   .arg(::Look::plain(before.mid(before.lastIndexOf(QLatin1Char('.'))), 12), ending, is.isEmpty() ? QStringLiteral("a program") : is);
	}
	static const QRegularExpression gap(QStringLiteral("\\s{5,}\\S{1,12}$"));
	if (name.contains(gap))
		odd += QStringLiteral("There are many spaces before the end of the name, “%1”.").arg(ending);
	return odd;
}

static QString beginning(const QByteArray &head, int most = 40, int longest = 200)
{
	QStringDecoder utf8(QStringDecoder::Utf8);
	const QString text = utf8.decode(head);
	if (utf8.hasError() || head.contains('\0'))
		return {};
	QString out;
	int lines = 0;
	for (const QStringView line : QStringTokenizer(text, u'\n')) {
		out += ::Look::shown(line.left(longest).toString().replace(QLatin1Char('\t'), QLatin1String("    ")).remove(QLatin1Char('\r'))) + QLatin1Char('\n');
		if (++lines == most)
			break;
	}
	return out.trimmed().isEmpty() ? QString() : out;
}

Look look(const QString &path)
{
	Look found;
	const QString name = path.mid(path.lastIndexOf(QLatin1Char('/')) + 1);
	const int fd = ::open(QFile::encodeName(path).constData(), O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOCTTY);
	struct stat s;
	if (fd < 0 || fstat(fd, &s) || !S_ISREG(s.st_mode)) {	// a pipe or a device would keep us waiting
		if (fd >= 0)
			close(fd);
		found.odd = oddities(name, {});
		return found;
	}
	QByteArray head(16384, '\0');
	head.resize(std::max<ssize_t>(0, pread(fd, head.data(), head.size(), 0)));
	char origin[2048];
	const ssize_t n = fgetxattr(fd, "user.xdg.origin.url", origin, sizeof origin);
	close(fd);

	found.odd = oddities(name, head);
	if (n > 0)
		found.origin = ::Look::plain(QUrl(QString::fromUtf8(origin, n)).toDisplayString(), 400);	// without a password
	if (!head.isEmpty()) {
		static const QMimeDatabase types;
		const QMimeType says = types.mimeTypeForFile(name, QMimeDatabase::MatchExtension), is = types.mimeTypeForData(head);
		if (!is.isDefault() && is.name() != QLatin1String("text/plain") && !says.isDefault() && !says.inherits(is.name()) && !is.inherits(says.name()))
			found.contents = is.comment();
		if (is.inherits(QStringLiteral("text/plain")))
			found.text = beginning(head);
	}
	return found;
}

QString text(const QString &path)
{
	const int fd = ::open(QFile::encodeName(path).constData(), O_RDONLY | O_CLOEXEC | O_NONBLOCK | O_NOCTTY);
	QFile file;
	struct stat s;
	if (fd < 0 || fstat(fd, &s) || !S_ISREG(s.st_mode) || !file.open(fd, QIODevice::ReadOnly, QFileDevice::AutoCloseHandle)) {
		if (fd >= 0)
			close(fd);
		return {};
	}
	const QByteArray head = file.read(512 * 1024);
	QString text = beginning(head, 20000, 2000);
	if (!text.isEmpty() && (s.st_size > head.size() || head.count('\n') > 20000))
		text += QStringLiteral("\n… The file goes on. Open it to see the rest.");
	return text;
}

void hash(QPromise<QString> &promise, const QString &path)
{
	QFile file(path);
	QCryptographicHash sum(QCryptographicHash::Sha256);
	if (!file.open(QIODevice::ReadOnly | QIODevice::Unbuffered)) {
		promise.addResult(QString());
		return;
	}
	const qint64 all = std::max<qint64>(file.size(), 1);
	promise.setProgressRange(0, 100);
	QByteArray part(1 << 20, Qt::Uninitialized);
	qint64 done = 0;
	for (qint64 n; (n = file.read(part.data(), part.size())) != 0;) {
		if (promise.isCanceled())
			return;
		if (n < 0) {
			promise.addResult(QString());
			return;
		}
		sum.addData(QByteArrayView(part.constData(), n));
		done += n;
		promise.setProgressValue(int(std::min<qint64>(100, done * 100 / all)));
	}
	promise.addResult(QString::fromLatin1(sum.result().toHex()));
}
}
