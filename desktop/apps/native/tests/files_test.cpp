/* Tests of the file manager with real files, in a home folder of their own.
 * Run with -DTESTS=ON: files-test, or files-test NAME for one of them. */
#include "details.h"
#include "facts.h"
#include "look.h"
#include "model.h"
#include "nearby.h"
#include "network.h"
#include "pane.h"
#include "places.h"
#include "previews.h"
#include "quick.h"
#include "service.h"
#include "settings.h"
#include "start.h"
#include "terminal.h"
#include "unfinished.h"
#include "view.h"
#include "window.h"

#include <KDirWatch>
#include <KIO/CopyJob>
#include <KIO/FileUndoManager>
#include <KIO/Paste>
#include <KJob>
#include <KUrlComboBox>
#include <KUrlNavigator>
#include <KZip>
#include <QApplication>
#include <QBuffer>
#include <QClipboard>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusInterface>
#include <QDBusReply>
#include <QDialogButtonBox>
#include <QDialog>
#include <QDir>
#include <QDropEvent>
#include <QImage>
#include <QLabel>
#include <QLibraryInfo>
#include <QLineEdit>
#include <QListView>
#include <QLocale>
#include <QMenu>
#include <QMimeData>
#include <QPainter>
#include <QPdfWriter>
#include <QPlainTextEdit>
#include <QProcess>
#include <QPushButton>
#include <QRandomGenerator>
#include <QSignalSpy>
#include <QStackedWidget>
#include <QStandardPaths>
#include <QTabBar>
#include <QTcpServer>
#include <QTemporaryDir>
#include <QTest>
#include <QTreeView>
#include <QUdpSocket>
#include <QToolButton>
#include <QUrlQuery>
#include <QtConcurrentRun>

#include <sys/stat.h>
#include <sys/xattr.h>

using namespace Qt::StringLiterals;

static QString s_home;

static QUrl url(const QString &path)
{
	return QUrl::fromLocalFile(path);
}

static void write(const QString &path, const QByteArray &content = "x")
{
	QDir().mkpath(QFileInfo(path).path());
	QFile f(path);
	QVERIFY2(f.open(QIODevice::WriteOnly), qPrintable(path));
	f.write(content);
}

static QByteArray read(const QString &path)
{
	QFile f(path);
	return f.open(QIODevice::ReadOnly) ? f.readAll() : QByteArray("(not there)");
}

static QStringList names(const FolderModel *m)
{
	QStringList all;
	for (int r = 0; r < m->rowCount(); ++r)
		all += m->index(r, 0).data().toString();
	return all;
}

/** A folder of its own for each test. */
class Folder
{
public:
	Folder()
		: m_dir(s_home + "/test-XXXXXX")
	{
	}
	QString operator()(const QString &name = {}) const
	{
		return name.isEmpty() ? m_dir.path() : m_dir.path() + '/' + name;
	}
	QStringList list() const
	{
		return QDir(m_dir.path()).entryList(QDir::AllEntries | QDir::Hidden | QDir::NoDotAndDotDot, QDir::Name);
	}

private:
	QTemporaryDir m_dir;
};

/** Wayland only says that a window is there, not that keys go to it already. */
static bool waitForKeys(QWidget *window)
{
	return QTest::qWaitFor([window] {
		return QApplication::activeWindow() == window;
	}, 10000);
}

/** Once another program has copied something, Wayland takes what this one copies only after a real key or click. */
static bool canCopy()
{
	const QString text = "from the test";
	QApplication::clipboard()->setText(text);
	return !QTest::qWaitFor([&text] {
		return QApplication::clipboard()->text() != text;
	}, 1000);
}

/** A window that is closed at the end of a test. */
class Shown
{
public:
	explicit Shown(const QUrl &where, const QList<QUrl> &choose = {})
		: w(new Window(where, choose))
	{
		w->show();
		w->activateWindow();
		(void)waitForKeys(w);
		wait();
	}
	~Shown()
	{
		if (!w)
			return;
		if (QTest::currentTestFailed())
			say();
		w->close();
		QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
	}
	/** What was open when it failed: a question that nobody answered, for example. */
	static void say()
	{
		for (const QWidget *w : QApplication::topLevelWidgets()) {
			QStringList texts;
			for (const QLabel *label : w->findChildren<QLabel *>()) {
				if (label->isVisible())
					texts += label->text();
			}
			if (w->isVisible())
				qInfo() << w->metaObject()->className() << w->windowTitle() << texts;
		}
	}
	void wait() const
	{
		(void)QTest::qWaitFor([this] {
			return !w->pane()->model()->isBusy() && !w->pane()->model()->folder().isNull();
		});
		QTest::qWait(60);
	}
	void choose(const QStringList &files) const
	{
		QList<QUrl> urls;
		for (const QString &f : files)
			urls += w->pane()->folder().resolved(QUrl(w->pane()->folder().path() + '/' + QString::fromLatin1(QUrl::toPercentEncoding(f))));
		w->pane()->view()->choose(urls);
		QTest::qWait(60);
	}
	QWidget *focus() const
	{
		if (!QApplication::activeWindow() && QGuiApplication::platformName() == "offscreen") {
			w->activateWindow();	// KDE's progress window was there for a moment, and without a desktop nobody gives the keys back
			QTest::qWait(1);
		}
		QWidget *to = QApplication::focusWidget();
		return to ? to : w;
	}
	void key(int key, Qt::KeyboardModifiers with = {}) const
	{
		QTest::keyClick(focus(), Qt::Key(key), with);
	}
	/** Say yes to the question that KIO asks. */
	void confirm() const
	{
		QTRY_VERIFY_WITH_TIMEOUT(QApplication::activeModalWidget(), 10000);
		auto *box = QApplication::activeModalWidget()->findChild<QDialogButtonBox *>();
		QVERIFY(box);
		for (QAbstractButton *b : box->buttons()) {
			if (box->buttonRole(b) == QDialogButtonBox::AcceptRole || box->buttonRole(b) == QDialogButtonBox::YesRole) {
				b->click();
				w->activateWindow();
				QVERIFY(waitForKeys(w));
				return;
			}
		}
		QFAIL("The question has no button for yes");
	}
	void run(const char *action) const
	{
		QAction *a = w->action(action);
		(void)QTest::qWaitFor([a] {	// it follows what is chosen a moment later
			return a->isEnabled();
		}, 5000);
		a->trigger();
	}
	Window *operator->() const
	{
		return w;
	}
	QPointer<Window> w;
};

/** Closes each question and error as soon as it comes, and remembers what it said. */
class Asked
{
public:
	Asked()
	{
		QObject::connect(&m_clock, &QTimer::timeout, &m_clock, [this] {
			for (QWidget *w : QApplication::topLevelWidgets()) {
				auto *dialog = qobject_cast<QDialog *>(w);
				if (!dialog || !dialog->isVisible())
					continue;
				for (const QLabel *l : dialog->findChildren<QLabel *>())
					texts += l->text();
				dialog->reject();
			}
		});
		m_clock.start(100);
	}
	QStringList texts;

private:
	QTimer m_clock;
};

class FilesTest : public QObject
{
	Q_OBJECT
private Q_SLOTS:
	void init()
	{
		Settings().clear();
		QApplication::clipboard()->clear();
	}

	// What is said about files

	void textFromOutsideIsShownAsItIs()
	{
		const QChar mark = QChar::ReplacementCharacter;
		QCOMPARE(Look::shown(u"holiday\u202Egnp.exe"_s), "holiday" + QString(mark) + "gnp.exe");
		QCOMPARE(Look::shown(u"a\u200Bb\u2066c\nd"_s), QString("a%1b%1c%1d").arg(mark));
		QCOMPARE(Look::shown(u"Übung – 報告 😀 مرحبا"_s), u"Übung – 報告 😀 مرحبا"_s);
		QCOMPARE(Look::plain("one\n two\t three"), "one two three");
		QCOMPARE(Look::plain(QString(500, 'x'), 10).size(), 10);
		QCOMPARE((QStringList{Look::size(0), Look::size(1), Look::size(999), Look::size(1234567)}).join('|'), u"0\u00A0bytes|1\u00A0byte|999\u00A0bytes|1.2\u00A0MB"_s);
	}

	void englishWordsHaveEnglishDigits()
	{
		const QLocale before;
		QApplication::setLayoutDirection(Qt::RightToLeft);
		const QDateTime day({2020, 3, 7}, {15, 4});
		Look::english(QLocale("ar_EG"));
		QCOMPARE(QApplication::layoutDirection(), Qt::LeftToRight);
		QCOMPARE(Look::size(1500), u"1.5\u00A0kB"_s);
		QCOMPARE(Look::moment(day), "7 Mar 2020");
		QVERIFY(QLocale().toString(day.time(), QLocale::ShortFormat).startsWith("3:04"));
		Look::english(QLocale("fa_IR"));
		QCOMPARE(QLocale().toString(day.time(), QLocale::ShortFormat), "15:04");
		QLocale::setDefault(QLocale("de_DE"));
		Look::english(QLocale("de_DE"));
		QCOMPARE(Look::size(1500), u"1,5\u00A0kB"_s);		// the others keep their own
		QLocale::setDefault(before);
	}

	void namesThatPretend_data()
	{
		QTest::addColumn<QString>("name");
		QTest::addColumn<QByteArray>("head");
		QTest::addColumn<QString>("says");
		const QByteArray windows = "MZ\x90", program = "\x7F" "ELF", script = "#!/bin/sh\n", pdf = "%PDF-1.7", none;
		QTest::newRow("a plain document") << "report.pdf" << pdf << QString();
		QTest::newRow("a plain picture") << "photo.png" << QByteArray("\x89PNG") << QString();
		QTest::newRow("a plain script") << "scan.sh" << script << QString();
		QTest::newRow("a script without an ending") << "scan" << script << QString();
		QTest::newRow("a plain program") << "setup.exe" << windows << QString();
		QTest::newRow("a version in the name") << "tool-1.2.exe" << windows << QString();
		QTest::newRow("a starter") << "tool.desktop" << QByteArray("[Desktop Entry]\nType=Application") << QString();
		QTest::newRow("a packed text") << "notes.txt.gz" << QByteArray("\x1F\x8B") << QString();
		QTest::newRow("a source file") << "main.py" << QByteArray("#!/usr/bin/env python3\n") << QString();
		QTest::newRow("a program as a document") << "statement.pdf" << program << "this is a program for Linux";
		QTest::newRow("a program as a picture") << "photo.jpg" << windows << "this is a program for Windows";
		QTest::newRow("a script as a text") << "readme.txt" << script << "this is a script";
		QTest::newRow("two endings") << "invoice.pdf.exe" << windows << "“.pdf” in the name, but it ends in “.exe”";
		QTest::newRow("two endings and a shortcut") << "invoice.pdf.lnk" << QByteArray("\x4C\0\0\0\x01\x14\x02\0", 8) << "ends in “.lnk”. This is a shortcut for Windows";
		QTest::newRow("two endings and a starter") << "photo.jpg.desktop" << QByteArray("[Desktop Entry]\n") << "This is a starter";
		QTest::newRow("a long gap") << "invoice.pdf                                .exe" << windows << "many spaces before the end";
		QTest::newRow("letters turned round") << u"holiday\u202Egnp.exe"_s << windows << "hidden characters";
		QTest::newRow("nothing in it") << "report.pdf" << none << QString();
	}

	void namesThatPretend()
	{
		QFETCH(QString, name);
		QFETCH(QByteArray, head);
		QFETCH(QString, says);
		const QString all = Facts::oddities(name, head).join('\n');
		if (says.isEmpty())
			QCOMPARE(all, QString());
		else
			QVERIFY2(all.contains(says), qPrintable(all));
		QVERIFY(!all.contains(QChar(0x202E)));
	}

	void factsAboutAFile()
	{
		Folder f;
		write(f("a.txt"), "first\tline\r\nsecond \xE2\x80\xAE" "line\n");
		QCOMPARE(Facts::look(f("a.txt")).text, "first    line\nsecond " + QString(QChar::ReplacementCharacter) + "line\n\n");
		write(f("b.txt"), QByteArray("\x89PNG\r\n\x1A\n\0\0\0\rIHDR", 16));
		QCOMPARE(Facts::look(f("b.txt")).contents, "PNG image");
		write(f("c.bin"), QByteArray(100, '\0'));
		QVERIFY(Facts::look(f("c.bin")).text.isEmpty());
		const char origin[] = "https://me:secret@example.org/a.txt?x=1";
		if (!setxattr(QFile::encodeName(f("a.txt")).constData(), "user.xdg.origin.url", origin, strlen(origin), 0))
			QCOMPARE(Facts::look(f("a.txt")).origin, "https://me@example.org/a.txt?x=1");
		// A pipe would keep whoever opens it waiting for ever
		QCOMPARE(mkfifo(QFile::encodeName(f("pipe.pdf")).constData(), 0600), 0);
		QVERIFY(Facts::look(f("pipe.pdf")).text.isEmpty());
		QVERIFY(Facts::look(f("not there")).odd.isEmpty());
	}

	void checksums()
	{
		Folder f;
		write(f("abc"), "abc");
		QCOMPARE(QtConcurrent::run(&Facts::hash, f("abc")).result(), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
		QCOMPARE(QtConcurrent::run(&Facts::hash, f("not there")).result(), QString());
	}

	void aFolderNameIsNoCommand()
	{
		QCOMPARE(Terminal::command("/home/me/my files"), " cd -- '/home/me/my files'\r");
		QCOMPARE(Terminal::command("/tmp/a'; touch /tmp/x; '"), QStringLiteral(" cd -- '/tmp/a'\\''; touch /tmp/x; '\\'''\r"));
		QCOMPARE(Terminal::command("/tmp/a\x03touch x\r"), QString());
		QCOMPARE(Terminal::command("/tmp/a\nb"), QString());
		QCOMPARE(Terminal::command("/tmp/a\x1B[31m"), QString());
	}

	// The list of files

	void filesAreInOrder()
	{
		Folder f;
		for (const char *n : {"b10.txt", "b9.txt", "a.txt", "B1.txt", ".hidden", ".also"})
			write(f(n), QByteArray(qstrlen(n), 'x'));
		for (const char *n : {"zoo", "Alpha", ".git"})
			QDir().mkpath(f(n));
		FolderModel m(nullptr);
		m.open(url(f()));
		QTRY_COMPARE(names(&m), QStringList({"Alpha", "zoo", "a.txt", "B1.txt", "b9.txt", "b10.txt"}));
		m.setShowHidden(true);
		QTRY_COMPARE(names(&m), QStringList({"Alpha", "zoo", ".git", "a.txt", "B1.txt", "b9.txt", "b10.txt", ".also", ".hidden"}));
		m.sort(FolderModel::Name, Qt::DescendingOrder);
		QCOMPARE(names(&m), QStringList({"zoo", "Alpha", ".git", "b10.txt", "b9.txt", "B1.txt", "a.txt", ".hidden", ".also"}));
		m.setShowHidden(false);
		m.sort(FolderModel::Size, Qt::DescendingOrder);
		QTRY_COMPARE(names(&m), QStringList({"Alpha", "zoo", "b10.txt", "B1.txt", "b9.txt", "a.txt"}));
		QCOMPARE(m.count().files, 4);
		QCOMPARE(m.count().folders, 2);
		QCOMPARE(m.count().bytes, 24);
	}

	void theListFollowsTheDisk()
	{
		Folder f;
		write(f("a"));
		write(f("c"));
		FolderModel m(nullptr);
		m.open(url(f()));
		QTRY_COMPARE(names(&m), QStringList({"a", "c"}));
		const QPersistentModelIndex c = m.find(url(f("c")));
		write(f("b"));
		QTRY_COMPARE_WITH_TIMEOUT(names(&m), QStringList({"a", "b", "c"}), 10000);
		QCOMPARE(c.row(), 2);
		QFile::remove(f("a"));
		QTRY_COMPARE_WITH_TIMEOUT(names(&m), QStringList({"b", "c"}), 10000);
		for (int i = 0; i < 40; ++i)
			write(f(QString("n%1").arg(i)));
		QTRY_COMPARE_WITH_TIMEOUT(m.rowCount(), 42, 10000);
		QCOMPARE(names(&m).last(), "n39");
		QCOMPARE(c.data().toString(), "c");
	}

	void aFilterSortsOut()
	{
		Folder f;
		for (const char *n : {"report.pdf", "Report 2.PDF", "notes.txt", "a+b.txt"})
			write(f(n));
		FolderModel m(nullptr);
		m.open(url(f()));
		QTRY_COMPARE(m.rowCount(), 4);
		m.setFilter("report");
		QCOMPARE(names(&m), QStringList({"Report 2.PDF", "report.pdf"}));
		m.setFilter("*.txt");
		QCOMPARE(names(&m), QStringList({"a+b.txt", "notes.txt"}));
		m.setFilter("a+");	// is text, and no pattern
		QCOMPARE(names(&m), QStringList({"a+b.txt"}));
		write(f("a+c.txt"));
		write(f("other.txt"));
		QTRY_COMPARE_WITH_TIMEOUT(names(&m), QStringList({"a+b.txt", "a+c.txt"}), 10000);
		m.setFilter({});
		QCOMPARE(m.rowCount(), 6);
	}

	void manyFiles()
	{
		Folder f;
		const int n = 20000;
		for (int i = 0; i < n; ++i) {
			QFile file(f(QString("file %1.txt").arg((i * 7919) % n)));
			QVERIFY(file.open(QIODevice::WriteOnly));
		}
		Shown w(url(s_home));
		QElapsedTimer t;
		t.start();
		w->pane()->go(url(f()));
		QTRY_VERIFY_WITH_TIMEOUT(w->pane()->model()->rowCount() > 0, 20000);
		const qint64 first = t.elapsed();
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->model()->rowCount(), n, 20000);
		QTRY_VERIFY_WITH_TIMEOUT(!w->pane()->model()->isBusy(), 20000);
		QCoreApplication::processEvents();
		const qint64 all = t.restart();
		w->pane()->view()->sort(FolderModel::Modified, Qt::DescendingOrder);
		w->pane()->view()->sort(FolderModel::Name, Qt::DescendingOrder);
		QCoreApplication::processEvents();
		const qint64 sorted = t.restart();
		w->pane()->view()->chooseAll();
		w.wait();
		const qint64 chosen = t.elapsed();
		qInfo("20,000 files: the first after %lld ms, all after %lld ms, sorted twice in %lld ms, all chosen in %lld ms", first, all, sorted, chosen);
		QCOMPARE(names(w->pane()->model()).first(), "file 19999.txt");
		QCOMPARE(w->pane()->view()->chosen().size(), n);
		QVERIFY(all < 6000 * std::max(1, qEnvironmentVariableIntValue("SLOW")));	// for a computer that is only emulated

		w.choose({"file 0.txt"});	// a copy of so many says of each that it is there, and all are chosen in the end
		w->pane()->expect();
		t.restart();
		for (int i = 0; i < n; ++i)
			w->pane()->made(url(f(QString("file %1.txt").arg(i))));
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->view()->chosen().size(), n, 20000);
		QVERIFY2(t.elapsed() < 6000 * std::max(1, qEnvironmentVariableIntValue("SLOW")), qPrintable(QString::number(t.elapsed())));
	}

	// Small pictures

	void pictures()
	{
		if (Previews::sandbox(Previews::program).isEmpty())
			QSKIP("valcon-picture or bubblewrap is not installed");
		Folder f;
		QImage red(400, 200, QImage::Format_RGB32), half(100, 100, QImage::Format_ARGB32);
		red.fill(Qt::red);
		half.fill(QColor(0, 0, 255, 100));
		red.save(f("red.png"));
		red.save(f("red.jpg"));
		half.save(f("half.png"));
		write(f("drawing.svg"), "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 20'><rect width='10' height='20' fill='#00ff00'/></svg>");
		{
			QPdfWriter pdf(f("two pages.pdf"));
			QPainter p(&pdf);
			p.fillRect(0, 0, 9000, 9000, Qt::blue);
			pdf.newPage();
		}
		write(f("broken.png"), "\x89PNG\r\n\x1A\nnothing");
		write(f("notes.txt"), "text");
		Previews &all = Previews::self();
		const auto get = [&](const char *name) {
			const KFileItem item(url(f(name)));
			(void)QTest::qWaitFor([&] {
				return !all.get(item, 128).isNull() || all.failed(item, 128);
			}, 20000);
			const Previews::Picture *p = all.find(item, 128);
			return p ? *p : Previews::Picture();
		};
		QCOMPARE(get("red.png").pixmap.size(), QSize(128, 64));
		QCOMPARE(get("red.png").full, QSize(400, 200));
		QCOMPARE(get("red.png").pixmap.toImage().pixelColor(60, 30), QColor(Qt::red));
		QVERIFY(!get("red.png").pixmap.hasAlphaChannel());
		QCOMPARE(get("red.jpg").pixmap.size(), QSize(128, 64));
		QCOMPARE(get("half.png").pixmap.size(), QSize(100, 100));	// not made larger
		QCOMPARE(get("half.png").pixmap.toImage().pixelColor(5, 5).alpha(), 100);
		QCOMPARE(get("drawing.svg").pixmap.size(), QSize(64, 128));
		QCOMPARE(get("two pages.pdf").pages, 2);
		QCOMPARE(get("two pages.pdf").pixmap.toImage().pixelColor(40, 40), QColor(Qt::blue));
		QVERIFY(get("broken.png").pixmap.isNull());
		QVERIFY(all.failed(KFileItem(url(f("broken.png"))), 128));
		QVERIFY(!Previews::can(KFileItem(url(f("notes.txt")))));
		QVERIFY2(!QDir(s_home + "/.cache/thumbnails").exists(), "A picture of a file was written to the disk");
	}

	void brokenPicturesOnlyCostTheirFolder()
	{
		const QString was = Previews::program;
		const auto back = qScopeGuard([&was] {
			Previews::program = was;
		});
		Previews::program = "/usr/bin/false";	// a helper that always crashes
		Folder f;
		QDir().mkpath(f("broken"));
		QImage red(9, 9, QImage::Format_RGB32);
		red.fill(Qt::red);
		for (int i = 0; i < 9; ++i)
			red.save(f(QString("broken/%1.png").arg(i)));
		red.save(f("good.png"));
		const KFileItem good(url(f("good.png")));
		if (Previews::sandbox(Previews::program).isEmpty())
			QSKIP("bubblewrap is not installed");
		// The helpers of the tests before are still there, and they work
		QProcess::execute("pkill", {"-KILL", "-P", QString::number(QCoreApplication::applicationPid()), "-f", was});
		QTest::qWait(300);
		Shown w(url(f("broken")));
		QTRY_VERIFY_WITH_TIMEOUT(Previews::self().failed(good, 77), 20000);
		w->go(url(s_home));
		QVERIFY(!Previews::self().failed(good, 77));
	}

	void picturesOfDocuments()
	{
		if (Previews::sandbox(Previews::program).isEmpty())
			QSKIP("valcon-picture or bubblewrap is not installed");
		Folder f;
		const auto painted = [](QColor color) {
			QImage image(120, 160, QImage::Format_RGB32);
			image.fill(color);
			QByteArray bytes;
			QBuffer buffer(&bytes);
			image.save(&buffer, "PNG");
			return bytes;
		};
		const QByteArray red = painted(Qt::red), blue = painted(Qt::blue);
		const auto pack = [&](const char *name, const QList<QPair<QString, QByteArray>> &files) {
			KZip zip(f(name));
			QVERIFY(zip.open(QIODevice::WriteOnly));
			for (const auto &[path, data] : files)
				QVERIFY(zip.writeFile(path, data));
		};
		const QByteArray types = "<Types/>", container = "<container xmlns='urn:oasis:names:tc:opendocument:xmlns:container'><rootfiles><rootfile full-path='OPS/book.opf'/></rootfiles></container>";
		pack("letter.docx", {{"[Content_Types].xml", types}, {"word/media/image1.png", blue}, {"docProps/thumbnail.jpeg", red}});
		pack("macros.xlsm", {{"[Content_Types].xml", types}, {"docProps/thumbnail.png", red}});
		pack("plain.pptx", {{"[Content_Types].xml", types}, {"ppt/media/image1.png", blue}});
		pack("text.odt", {{"mimetype", "application/vnd.oasis.opendocument.text"}, {"Thumbnails/thumbnail.png", red}});
		pack("new.epub", {{"mimetype", "application/epub+zip"}, {"META-INF/container.xml", container}, {"a.png", blue}, {"cover 1.png", red},
			{"OPS/book.opf", "<package xmlns='http://www.idpf.org/2007/opf'><manifest><item id='x' href='../a.png'/><item id='y' href='../cover%201.png' properties='svg cover-image'/></manifest></package>"}});
		pack("old.epub", {{"mimetype", "application/epub+zip"}, {"META-INF/container.xml", container}, {"OPS/c.png", red},
			{"OPS/book.opf", "<package><metadata><meta name='cover' content='y'/></metadata><manifest><item id='y' href='c.png'/></manifest></package>"}});
		pack("bare.epub", {{"mimetype", "application/epub+zip"}, {"META-INF/container.xml", container}, {"OPS/book.opf", "<package"}, {"a.png", blue}});
		pack("comic.cbz", {{"__MACOSX/0.png", blue}, {"ch/page10.png", blue}, {"ch/page2.png", red}, {"readme.txt", "x"}});
		pack("files.zip", {{"a.png", blue}});
		write(f("broken.docx"), read(f("letter.docx")).left(200));

		Previews &all = Previews::self();
		for (const char *name : {"letter.docx", "macros.xlsm", "text.odt", "new.epub", "old.epub", "comic.cbz", "plain.pptx", "bare.epub", "broken.docx"}) {
			const KFileItem item(url(f(name)));
			QVERIFY2(Previews::can(item), name);
			QTRY_VERIFY_WITH_TIMEOUT(!all.get(item, 80).isNull() || all.failed(item, 80), 20000);
			const auto *p = all.find(item, 80);
			if (!strcmp(name, "plain.pptx") || !strcmp(name, "bare.epub") || !strcmp(name, "broken.docx")) {
				QVERIFY2(!p, name);
				continue;
			}
			QVERIFY2(p, name);
			QCOMPARE(p->pixmap.size(), QSize(60, 80));
			QCOMPARE(p->pixmap.toImage().pixelColor(30, 40), QColor(Qt::red));
			QVERIFY(p->full.isEmpty());	// the document has another size
		}
		QVERIFY(!Previews::can(KFileItem(url(f("files.zip")))));

		// One picture that unpacks to far more than it says is no harm to the next
		QByteArray bomb = QByteArray("\x89PNG\r\n\x1A\n") + QByteArray(200'000'000, '\0');
		pack("bomb.docx", {{"docProps/thumbnail.png", bomb}});
		const KFileItem bad(url(f("bomb.docx"))), good(url(f("letter.docx")));
		QTRY_VERIFY_WITH_TIMEOUT(all.get(bad, 90).isNull() && all.failed(bad, 90), 20000);
		QTRY_VERIFY_WITH_TIMEOUT(!all.get(good, 90).isNull(), 20000);
	}

	void picturesOfHostileFiles()
	{
		if (Previews::sandbox(Previews::program).isEmpty())
			QSKIP("valcon-picture or bubblewrap is not installed");
		Folder f;
		QImage image(64, 64, QImage::Format_ARGB32);
		image.fill(Qt::darkGreen);
		QRandomGenerator dice(7);
		QStringList files;
		for (const char *type : {"png", "jpg", "gif", "webp", "bmp", "tiff"}) {
			const QString good = f(QString("good.") + type);
			if (!image.save(good))
				continue;
			const QByteArray bytes = read(good);
			for (int i = 0; i < 25; ++i) {
				QByteArray bad = bytes;
				for (int k = 0; k < 12; ++k)
					bad[dice.bounded(8, int(bad.size()))] = char(dice.bounded(256));
				files += f(QString("bad %1.%2").arg(i).arg(type));
				write(files.last(), bad);
			}
		}
		// A picture of 60,000 by 60,000 points in a few bytes
		QByteArray bomb("\x89PNG\r\n\x1A\n\0\0\0\rIHDR\0\0\xEA\x60\0\0\xEA\x60\x08\x06\0\0\0", 29);
		files += f("bomb.png");
		write(files.last(), bomb + QByteArray(64, 'x'));
		files += f("good.png");
		Previews &all = Previews::self();
		QElapsedTimer t;
		t.start();
		for (const QString &path : files)
			all.get(KFileItem(url(path)), 96);
		QTRY_VERIFY_WITH_TIMEOUT(std::all_of(files.cbegin(), files.cend(), [&](const QString &path) {
			const KFileItem item(url(path));
			return all.find(item, 96) || all.failed(item, 96) || (all.get(item, 96), false);
		}), 60000);
		qInfo("%lld damaged pictures took %lld ms", qint64(files.size()), t.elapsed());
		QVERIFY(all.find(KFileItem(url(f("good.png"))), 96));
	}

	void picturesOfFilms()
	{
		if (Previews::sandbox(Previews::program).isEmpty() || QStandardPaths::findExecutable("ffmpeg").isEmpty())
			QSKIP("valcon-picture, bubblewrap or ffmpeg is not installed");
		Folder f;
		const auto make = [&](const QString &command, const char *name) {
			QProcess p;
			p.setWorkingDirectory(f("."));
			p.start("ffmpeg", QStringList{"-v", "error", "-y"} + command.split(' ') + QStringList{name});
			return p.waitForFinished(60000) && !p.exitCode();
		};
		// Black for the first half second, then red
		const QString scene = "-f lavfi -i color=black:s=640x360:r=10:d=0.5 -f lavfi -i color=red:s=640x360:r=10:d=9.5 -filter_complex concat=n=2:v=1 -g 5";
		QVERIFY(make(scene + " -c:v mpeg4 -q:v 2", "film.mp4"));
		QVERIFY(make(scene + " -c:v mpeg4 -q:v 2", "film.mkv"));
		QVERIFY(make(scene + " -c:v mpeg4 -q:v 2", "film.avi"));
		QVERIFY(make("-f lavfi -i color=red:s=640x360:r=10:d=3 -c:v mpeg4 -g 500", "television.ts"));	// one whole picture, at the start
		QVERIFY(make("-display_rotation 90 -i film.mp4 -c copy", "phone.mp4"));
		QVERIFY(make("-i film.mp4 -c copy -aspect 1:1", "narrow.mp4"));
		QImage cover(300, 300, QImage::Format_RGB32);
		cover.fill(Qt::blue);
		QVERIFY(cover.save(f("cover.png")));
		QVERIFY(make("-f lavfi -i anullsrc=d=1 -c:a flac", "plain.flac"));
		QVERIFY(make("-i plain.flac -i cover.png -map 0 -map 1 -c copy -disposition:v attached_pic", "song.flac"));
		// What names other files is not followed
		write(f("list.m3u8"), "#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nfilm.mp4\n#EXT-X-ENDLIST\n");
		QVERIFY(QFile::copy(f("list.m3u8"), f("list.mp4")));

		Previews &all = Previews::self();
		const auto get = [&](const QString &name) {
			const KFileItem item(url(f(name)));
			(void)QTest::qWaitFor([&] {
				return !all.get(item, 128).isNull() || all.failed(item, 128);
			}, 20000);
			const Previews::Picture *p = all.find(item, 128);
			return p ? *p : Previews::Picture();
		};
		const auto isRed = [](const QPixmap &p) {
			const QColor c = p.toImage().pixelColor(p.width() / 2, p.height() / 2);
			return c.red() > 230 && c.green() < 25 && c.blue() < 25;
		};
		for (const char *name : {"film.mp4", "film.mkv", "film.avi", "television.ts"}) {
			QCOMPARE(get(name).pixmap.size(), QSize(128, 72));
			QCOMPARE(get(name).full, QSize(640, 360));
			QVERIFY2(isRed(get(name).pixmap), name);
		}
		QCOMPARE(get("phone.mp4").pixmap.size(), QSize(72, 128));
		QCOMPARE(get("phone.mp4").full, QSize(360, 640));
		QCOMPARE(get("narrow.mp4").pixmap.size(), QSize(128, 128));
		QCOMPARE(get("song.flac").pixmap.size(), QSize(128, 128));
		QCOMPARE(get("song.flac").pixmap.toImage().pixelColor(60, 60), QColor(Qt::blue));
		QVERIFY(get("song.flac").full.isEmpty());
		QVERIFY(get("plain.flac").pixmap.isNull());
		QVERIFY(get("list.m3u8").pixmap.isNull());
		QVERIFY(get("list.mp4").pixmap.isNull());

		// Damaged films don't stop the good ones
		QRandomGenerator dice(5);
		QStringList files;
		for (const char *type : {"mp4", "mkv", "avi"}) {
			const QByteArray bytes = read(f(QString("film.") + type));
			for (int i = 0; i < 20; ++i) {
				QByteArray bad = i % 4 ? bytes : bytes.left(dice.bounded(20, int(bytes.size())));
				for (int k = 0; k < 40; ++k)
					bad[dice.bounded(4, int(bad.size()))] = char(dice.bounded(256));
				files += f(QString("bad %1.%2").arg(i).arg(type));
				write(files.last(), bad);
			}
		}
		for (const QString &path : files)
			all.get(KFileItem(url(path)), 128);
		QTRY_VERIFY_WITH_TIMEOUT(std::all_of(files.cbegin(), files.cend(), [&](const QString &path) {
			const KFileItem item(url(path));
			return all.find(item, 128) || all.failed(item, 128) || (all.get(item, 128), false);
		}), 60000);
		QVERIFY(QFile::copy(f("film.mp4"), f("after.mp4")));
		QVERIFY(isRed(get("after.mp4").pixmap));
	}

	/** Look around with another program from inside the same walls. */
	void theSandboxForPictures()
	{
		QStringList command = Previews::sandbox("/usr/bin/python3");
		if (command.isEmpty())
			QSKIP("bubblewrap is not installed");
		write(s_home + "/secret", "secret");
		command += {"-c", R"(
import os, socket, sys
home = sys.argv[1]
print("home", os.path.exists(home), sorted(os.listdir("/")))
print("bus", [k for k in os.environ if "BUS" in k or "DISPLAY" in k or "RUNTIME" in k])
try:
    open("/usr/written", "w"); print("wrote")
except OSError: print("cannot write")
s = socket.socket(); s.settimeout(3)
try:
    s.connect(("1.1.1.1", 53)); print("connected")
except OSError: print("no network", [n for _, n in socket.if_nameindex()])
print("caps", [l for l in open("/proc/self/status") if l.startswith("CapEff")][0].split()[1])
print("processes", len([p for p in os.listdir("/proc") if p.isdigit()]))
)", s_home};
		QProcess p;
		const QString first = command.takeFirst();
		p.start(first, command);
		QVERIFY(p.waitForFinished(20000));
		const QByteArray out = p.readAllStandardOutput();
		QVERIFY2(out.contains("home False ['bin', 'dev', "), out + p.readAllStandardError());
		QVERIFY2(!out.contains("'home'") && !out.contains("'root'"), out);
		QVERIFY2(out.contains("bus []"), out);
		QVERIFY2(out.contains("cannot write"), out);
		QVERIFY2(out.contains("no network ['lo']"), out);
		QVERIFY2(out.contains("caps 0000000000000000"), out);
	}

	// The window

	void walking()
	{
		Folder f;
		write(f("one/two/three/file.txt"));
		write(f("one/other.txt"));
		Shown w(url(f()));
		w.choose({"one"});
		w.key(Qt::Key_Return);
		QTRY_COMPARE(w->pane()->url(), url(f("one")));
		w.wait();
		w.choose({"two"});
		w.key(Qt::Key_Return);
		w.wait();
		QCOMPARE(w->windowTitle(), "two");
		w.key(Qt::Key_Left, Qt::AltModifier);
		w.wait();
		QCOMPARE(w->pane()->url(), url(f("one")));
		QCOMPARE(w->pane()->view()->current().name(), "two");	// where the user came from
		w.key(Qt::Key_Right, Qt::AltModifier);
		w.wait();
		QCOMPARE(w->pane()->url(), url(f("one/two")));
		w.key(Qt::Key_Up, Qt::AltModifier);
		w.wait();
		QCOMPARE(w->pane()->url(), url(f("one")));
		QCOMPARE(w->pane()->view()->chosen().value(0).name(), "two");
		w.key(Qt::Key_Backspace);
		QTRY_COMPARE(w->pane()->url(), url(f("one/two")));
		w->go(url(f("one/two/three/file.txt")));	// a file: its folder, with the file chosen
		QTRY_COMPARE(w->pane()->url(), url(f("one/two/three")));
		QTRY_COMPARE(w->pane()->view()->chosen().value(0).name(), "file.txt");
		QDir(f("one/two")).removeRecursively();	// the ground is taken away
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->url(), url(f("one")), 15000);
		QVERIFY2(w->pane()->notice()->text().contains("is not there any more"), qPrintable(w->pane()->notice()->text()));
		w->go(url("/proc/1/fd"));
		QTRY_VERIFY(!w->pane()->notice()->text().isEmpty());
		w->go(url(f("nowhere")));
		QTRY_VERIFY2(w->pane()->notice()->text().contains("nowhere"), qPrintable(w->pane()->notice()->text()));
		w->pane()->up();
		QTRY_COMPARE(w->pane()->url(), url(f()));
		QVERIFY(w->pane()->notice()->text().isEmpty());
	}

	void tabs()
	{
		Folder f;
		write(f("a & b/x"));
		write(f("c/y"));
		Shown w(url(f("a & b")));
		w.run("new-tab");
		w.wait();
		QCOMPARE(w->tabs(), 2);
		w->go(url(f("c")));
		w.wait();
		QCOMPARE(w->windowTitle(), "c");
		w.run("next-tab");
		QCOMPARE(w->windowTitle(), "a & b");
		const auto *bar = w->findChild<QTabBar *>();
		QCOMPARE(bar->tabText(0), "a && b");
		QVERIFY(bar->isVisible());
		w->openTab(url(f()), false);
		QCOMPARE(w->tabs(), 3);
		QCOMPARE(w->windowTitle(), "a & b");
		w->closeTab(0);
		QCOMPARE(w->tabs(), 2);
		w->closeTab(0);
		QVERIFY(!bar->isVisible());
		w.run("reopen-tab");
		QTRY_COMPARE(w->tabs(), 2);
		w->closeTab(0);
		w->closeTab(0);	// the last one takes the window with it
		QTRY_VERIFY(!w.w);
	}

	void copyCutPasteUndo()
	{
		Folder f;
		write(f("from/a.txt"), "A");
		write(f("from/b.txt"), "B");
		QDir().mkpath(f("to"));
		Shown w(url(f("from")));
		if (!canCopy())
			QSKIP("Another program copied something before, and now it takes a real key. apps_test.py has one");
		w.choose({"a.txt", "b.txt"});
		w.key(Qt::Key_C, Qt::ControlModifier);
		QVERIFY(QApplication::clipboard()->mimeData()->hasUrls());
		w->go(url(f("to")));
		w.wait();
		w.key(Qt::Key_V, Qt::ControlModifier);
		QTRY_COMPARE_WITH_TIMEOUT(read(f("to/b.txt")), "B", 10000);
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->view()->chosen().size(), 2, 10000);	// what was pasted is chosen
		QCOMPARE(read(f("from/a.txt")), "A");
		QTRY_VERIFY(w->action("undo")->isEnabled());
		w.key(Qt::Key_Z, Qt::ControlModifier);
		w.confirm();
		QTRY_VERIFY_WITH_TIMEOUT(!QFile::exists(f("to/a.txt")) && !QFile::exists(f("to/b.txt")), 10000);

		w->go(url(f("from")));
		w.wait();
		w.choose({"a.txt"});
		w.key(Qt::Key_X, Qt::ControlModifier);
		const QModelIndex a = w->pane()->model()->find(url(f("from/a.txt")));
		QTRY_VERIFY(a.data(FolderModel::CutRole).toBool());
		QVERIFY(!w->pane()->model()->find(url(f("from/b.txt"))).data(FolderModel::CutRole).toBool());
		w->go(url(f("to")));
		w.wait();
		w.key(Qt::Key_V, Qt::ControlModifier);
		QTRY_COMPARE_WITH_TIMEOUT(read(f("to/a.txt")), "A", 10000);
		QTRY_VERIFY(!QFile::exists(f("from/a.txt")));
	}

	void keysRightAfterChoosing()
	{
		Folder f;
		write(f("a.txt"));
		Shown w(url(f()));
		w->pane()->view()->choose({url(f("a.txt"))});
		QVERIFY(!w->action("cut")->isEnabled());
		w.key(Qt::Key_X, Qt::ControlModifier);
		QTRY_VERIFY(w->pane()->model()->find(url(f("a.txt"))).data(FolderModel::CutRole).toBool());
	}

	void renaming()
	{
		Folder f;
		write(f("report.tar.gz"), "R");
		Shown w(url(f()));
		w.choose({"report.tar.gz"});
		w.key(Qt::Key_F2);
		auto *edit = qobject_cast<QLineEdit *>(QApplication::focusWidget());
		QVERIFY(edit);
		QCOMPARE(edit->selectedText(), "report");	// the ending stays, also for those who type at once
		QTest::keyClicks(edit, "res");
		// It grows meanwhile, such as a download
		write(f("report.tar.gz"), "RRR");
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->model()->count().bytes, 3, 10000);
		QTest::keyClicks(edit, "ult");
		QTest::keyClick(edit, Qt::Key_Return);
		QTRY_VERIFY(QFile::exists(f("result.tar.gz")));
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->view()->chosen().value(0).name(), "result.tar.gz", 10000);
		const auto rename = [&](const char *name) {
			w->pane()->rename(w->pane()->view()->chosen().value(0), name);
		};
		rename("..");
		QVERIFY(w->pane()->notice()->text().contains("cannot have the name"));
		rename("a/b");	// a slash cannot be in a name, so one that looks the same takes its place
		QTRY_COMPARE_WITH_TIMEOUT(f.list(), QStringList({u"a\u2044b"_s}), 10000);
		w.key(Qt::Key_Z, Qt::ControlModifier);
		QTRY_COMPARE_WITH_TIMEOUT(f.list(), QStringList({"result.tar.gz"}), 10000);
	}

	/** A script asks whether to run it. One in a client's folder could come from a program that was taken over, so there it never does. */
	void aScriptOfAClient()
	{
		const auto asks = [] {
			for (const QWidget *x : QApplication::topLevelWidgets()) {
				if (x->isVisible() && x->inherits("ExecutableFileOpenDialog"))
					return true;
			}
			return false;
		};
		const QString client = QDir::homePath() + "/engagements/one";
		for (const QString &folder : {QDir::homePath() + "/mine", client + "/work", client + "/tool-home"}) {
			QVERIFY(QDir().mkpath(folder));
			write(client + "/scope.toml");
			write(folder + "/a.sh", "#!/bin/sh\ntouch \"$0.ran\"\n");
			QVERIFY(QFile::setPermissions(folder + "/a.sh", QFile::ReadOwner | QFile::WriteOwner | QFile::ExeOwner));
			Shown w(url(folder));
			w.choose({"a.sh"});
			w.key(Qt::Key_Return);
			QCOMPARE(QTest::qWaitFor(asks, 3000), !folder.startsWith(client));
			for (QWidget *x : QApplication::topLevelWidgets()) {
				if (auto *box = qobject_cast<QDialog *>(x); box && box->isVisible())
					box->reject();
			}
			QVERIFY(!QFile::exists(folder + "/a.sh.ran"));
		}
	}

	/** Cancel the question whether to replace the other file: that file must not be the chosen one, because Delete could follow. */
	void aRenameThatIsNotDone()
	{
		Folder f;
		write(f("a.txt"), "A");
		write(f("b.txt"), "B");
		Shown w(url(f()));
		w.choose({"a.txt"});
		w->pane()->rename(w->pane()->view()->chosen().value(0), "b.txt");
		QDialog *question = nullptr;
		QTRY_VERIFY_WITH_TIMEOUT(question = [] {
			for (QWidget *x : QApplication::topLevelWidgets()) {
				if (x->isVisible() && x->inherits("KIO::RenameDialog"))
					return static_cast<QDialog *>(x);
			}
			return static_cast<QDialog *>(nullptr);
		}(), 10000);
		QCOMPARE(w->pane()->view()->chosen().value(0).name(), "a.txt");
		question->reject();
		QTest::qWait(500);
		QCOMPARE(w->pane()->view()->chosen().value(0).name(), "a.txt");
		QCOMPARE(read(f("b.txt")), "B");
	}

	void pasteBesideTheOriginal()
	{
		Folder f;
		write(f("a.txt"), "A");
		write(f("sub/b.txt"), "B");
		Shown w(url(f()));
		if (!canCopy())
			QSKIP("Another program copied something before, and now it takes a real key. apps_test.py has one");
		w.choose({"a.txt", "sub"});
		w.key(Qt::Key_X, Qt::ControlModifier);
		w.key(Qt::Key_V, Qt::ControlModifier);	// they are there already
		QTest::qWait(500);
		QCOMPARE(f.list().size(), 2);
		w.key(Qt::Key_C, Qt::ControlModifier);
		w.key(Qt::Key_V, Qt::ControlModifier);
		QTRY_COMPARE_WITH_TIMEOUT(f.list().size(), 4, 10000);	// without a question
		QCOMPARE(read(f("a.txt")), "A");
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->view()->chosen().size(), 2, 10000);
		for (const KFileItem &item : w->pane()->view()->chosen())
			QVERIFY(item.name() != "a.txt" && item.name() != "sub");
	}

	/** A browser copies a picture together with a piece of the page. */
	void pastePictureFromABrowser()
	{
		Folder f;
		Shown w(url(f()));
		if (!canCopy())
			QSKIP("Another program copied something before, and now it takes a real key");
		QTimer yes;	// the question has a loop of its own, so nothing after it runs meanwhile
		connect(&yes, &QTimer::timeout, &yes, [] {
			if (auto *question = qobject_cast<QDialog *>(QApplication::activeModalWidget()))
				question->accept();
		});
		yes.start(200);
		auto *page = new QMimeData;
		page->setHtml("<img src=x>");
		page->setImageData(QImage(8, 8, QImage::Format_RGB32));
		page->setData("image/png", "a picture");
		QApplication::clipboard()->setMimeData(page);
		w.run("paste");
		QTRY_COMPARE_WITH_TIMEOUT(f.list(), QStringList("pasted file.png"), 10000);
		QCOMPARE(read(f("pasted file.png")), "a picture");

		yes.stop();
		int questions = 0;
		QTimer no;
		connect(&no, &QTimer::timeout, &no, [&questions] {
			if (auto *question = qobject_cast<QDialog *>(QApplication::activeModalWidget())) {
				++questions;
				question->reject();
			}
		});
		no.start(200);
		w.run("paste");
		QTest::qWait(1500);
		QCOMPARE(questions, 1);	// and no error after it
		QCOMPARE(f.list().size(), 1);
	}

	void aNameThatIsTooLong()
	{
		Folder f;
		write(f("a.txt"), "A");
		Shown w(url(f()));
		Asked asked;
		w.choose({"a.txt"});
		w->pane()->rename(w->pane()->view()->chosen().value(0), QString(100, QChar(0x5831)));	// 300 bytes
		QTest::qWait(500);
		QVERIFY2(w->pane()->notice()->text().contains("too long"), qPrintable(w->pane()->notice()->text()));
		QVERIFY2(asked.texts.isEmpty(), qPrintable(asked.texts.join('|')));
		QCOMPARE(read(f("a.txt")), "A");
	}

	/** What was just made is chosen, but not again after the user chose another file: Delete would take the wrong one. */
	void theUsersChoiceStays()
	{
		Folder f;
		for (const char *n : {"a.txt", "c.txt", "grows.txt", ".hidden/x"})
			write(f(n));
		Shown w(url(f()));
		w.choose({"a.txt"});
		w->pane()->rename(w->pane()->view()->chosen().value(0), "b.txt");
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->view()->chosen().value(0).name(), "b.txt", 10000);
		QTest::qWait(200);
		w.choose({"c.txt"});
		write(f("grows.txt"), "more");
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->model()->count().bytes, 6, 3000);
		QTest::qWait(200);
		QCOMPARE(w->pane()->view()->chosen().size(), 1);
		QCOMPARE(w->pane()->view()->chosen().value(0).name(), "c.txt");
		// The folder that someone came from is hidden, and shows up later
		w->go(url(f(".hidden")));
		w.wait();
		w->pane()->up();
		w.wait();
		w.choose({"c.txt"});
		w.run("hidden");
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->model()->rowCount(), 4, 10000);
		QTest::qWait(200);
		QCOMPARE(w->pane()->view()->chosen().value(0).name(), "c.txt");
	}

	/** Also when it is one of several that just came: Delete would take all of them. */
	void oneOfThoseThatCame()
	{
		Folder f;
		Shown w(url(f()));
		w->pane()->expect();
		for (const char *n : {"a", "b"}) {
			write(f(n));
			w->pane()->made(url(f(n)));
		}
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->view()->chosen().size(), 2, 10000);
		w.choose({"a"});
		write(f("c"));
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->model()->rowCount(), 3, 10000);
		QTest::qWait(300);
		QCOMPARE(w->pane()->view()->chosen().size(), 1);
		QCOMPARE(w->pane()->view()->chosen().value(0).name(), "a");
	}

	void undoWaitsForTheLastStep()
	{
		Folder f;
		write(f("a.txt"));
		Shown w(url(f()));
		const auto rename = [&](const char *from, const char *to) {
			w->pane()->rename(KFileItem(url(f(from))), to);
		};
		QSignalSpy done(KIO::FileUndoManager::self(), &KIO::FileUndoManager::jobRecordingFinished);
		rename("a.txt", "b.txt");
		QTRY_COMPARE_WITH_TIMEOUT(done.size(), 1, 10000);
		rename("b.txt", "c.txt");
		w.run("undo");
		w.run("undo");	// this is still one step
		QTRY_COMPARE_WITH_TIMEOUT(done.size(), 2, 10000);
		QTRY_COMPARE_WITH_TIMEOUT(f.list(), QStringList({"b.txt"}), 10000);
		QTest::qWait(300);
		QCOMPARE(f.list(), QStringList({"b.txt"}));
	}

	void undoDoesNotWaitForLong()
	{
		struct Long : KJob {
			void start() override {}
			using KJob::emitResult;
		};
		Folder f;
		write(f("a.txt"));
		Shown w(url(f()));
		QSignalSpy done(KIO::FileUndoManager::self(), &KIO::FileUndoManager::jobRecordingFinished);
		QSignalSpy undone(KIO::FileUndoManager::self(), &KIO::FileUndoManager::undoJobFinished);
		w->pane()->rename(KFileItem(url(f("a.txt"))), "b.txt");
		QTRY_COMPARE_WITH_TIMEOUT(done.size(), 1, 10000);
		w->pane()->rename(KFileItem(url(f("b.txt"))), "c.txt");
		QTRY_COMPARE_WITH_TIMEOUT(done.size(), 2, 10000);
		auto *job = new Long;
		Window::latest(job);
		w.run("undo");
		QTRY_VERIFY(w->pane()->notice()->text().contains("not done yet"));
		QCOMPARE(undone.size(), 0);
		w.run("undo");	// once more, just before it is done
		job->emitResult();
		QTRY_COMPARE_WITH_TIMEOUT(undone.size(), 1, 10000);
		QTest::qWait(300);
		QCOMPARE(undone.size(), 1);
		QCOMPARE(f.list(), QStringList({"b.txt"}));
	}

	void trash()
	{
		Folder f;
		for (const char *n : {"a.txt", "b.txt", "c.txt"})
			write(f(n), n);
		Shown w(url(f()));
		w.choose({"a.txt"});
		w.key(Qt::Key_Delete);
		QTRY_VERIFY_WITH_TIMEOUT(!QFile::exists(f("a.txt")), 15000);
		QVERIFY(QFile::exists(s_home + "/.local/share/Trash/files/a.txt"));
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->view()->chosen().value(0).name(), "b.txt", 10000);	// the next one
		w.key(Qt::Key_Z, Qt::ControlModifier);
		QTRY_COMPARE_WITH_TIMEOUT(read(f("a.txt")), "a.txt", 15000);
		w.wait();
		w.choose({"c.txt"});
		w.key(Qt::Key_Delete);
		QTRY_VERIFY_WITH_TIMEOUT(!QFile::exists(f("c.txt")), 15000);
		w->go(QUrl("trash:/"));
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->model()->rowCount(), 1, 15000);
		w.wait();
		QCOMPARE(w->windowTitle(), "Trash");
		QVERIFY(!w->action("rename")->isEnabled() || w->pane()->view()->chosen().isEmpty());
		QCOMPARE(w->pane()->model()->index(0, FolderModel::Where).data().toString(), QString(f()).replace(s_home, "~"));
		w->pane()->view()->chooseAll();
		QTest::qWait(60);
		const QMenu *menu = w->menu(true);
		QVERIFY(menu->actions().contains(w->action("restore")));
		delete menu;
		w.run("restore");
		QTRY_COMPARE_WITH_TIMEOUT(read(f("c.txt")), "c.txt", 15000);
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->model()->rowCount(), 0, 15000);
	}

	void keysHeldOrPressedTwice()
	{
		Folder f;
		for (const char *n : {"a", "b", "c", "d"})
			write(f(n));
		QDir().mkpath(f("to"));
		Shown w(url(f()));
		Asked asked;
		w.choose({"a"});
		w.key(Qt::Key_Delete);
		w.key(Qt::Key_Delete);
		QTRY_VERIFY_WITH_TIMEOUT(!QFile::exists(f("a")), 15000);
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->view()->chosen().value(0).name(), "b", 10000);
		QTest::qWait(500);
		QVERIFY2(asked.texts.isEmpty(), qPrintable(asked.texts.join('|')));
		QVERIFY(QFile::exists(f("b")));
		QWidget *to = w.focus();
		QTest::keyPress(to, Qt::Key_Delete);
		for (int i = 0; i < 40; ++i) {
			QTest::simulateEvent(to, true, Qt::Key_Delete, Qt::NoModifier, QString(QChar(0x7F)), true, -1);
			QTest::qWait(30);
		}
		QTest::keyRelease(to, Qt::Key_Delete);
		QTest::qWait(500);
		QVERIFY2(asked.texts.isEmpty(), qPrintable(asked.texts.join('|')));
		QCOMPARE(f.list(), QStringList({"c", "d", "to"}));
		if (!canCopy())
			QSKIP("Another program copied something before, and now it takes a real key");
		w.choose({"c"});
		w.key(Qt::Key_X, Qt::ControlModifier);
		w->go(url(f("to")));
		w.wait();
		w.key(Qt::Key_V, Qt::ControlModifier);
		w.key(Qt::Key_V, Qt::ControlModifier);
		QTRY_VERIFY_WITH_TIMEOUT(QFile::exists(f("to/c")), 10000);
		QTest::qWait(1000);
		QVERIFY2(asked.texts.isEmpty(), qPrintable(asked.texts.join('|')));
	}

	/** One file whose place is taken must not keep the others in the trash. */
	void puttingBackWhereOnePlaceIsTaken()
	{
		Folder f;
		for (const char *n : {"a", "b", "c"})
			write(f(n), n);
		Shown w(url(f()));
		Asked asked;
		w->pane()->view()->chooseAll();
		QTest::qWait(60);
		w.key(Qt::Key_Delete);
		QTRY_VERIFY_WITH_TIMEOUT(f.list().isEmpty(), 15000);
		write(f("b"), "new");
		w->go(QUrl("trash:/"));
		w.wait();
		QList<QUrl> mine;
		const FolderModel *m = w->pane()->model();
		const QString where = QString(f()).replace(s_home, "~");
		QTRY_VERIFY_WITH_TIMEOUT(m->rowCount() >= 3, 15000);
		for (int r = 0; r < m->rowCount(); ++r) {
			if (m->index(r, FolderModel::Where).data().toString() == where)
				mine += m->item(m->index(r, 0)).url();
		}
		QCOMPARE(mine.size(), 3);
		w->pane()->view()->choose(mine);
		QTest::qWait(60);
		w.run("restore");
		QTRY_COMPARE_WITH_TIMEOUT(f.list(), QStringList({"a", "b", "c"}), 10000);
		QCOMPARE(read(f("b")), "new");
		QTRY_VERIFY2(w->pane()->notice()->text().contains("already exists"), qPrintable(w->pane()->notice()->text()));
		// The trash shows only the one that is still there
		QTRY_COMPARE_WITH_TIMEOUT(std::count_if(mine.begin(), mine.end(), [m](const QUrl &file) {
			return m->find(file).isValid();
		}), 1, 10000);
	}

	void aCopyGoesOnWithoutTheWindow()
	{
		if (QDBusConnection::sessionBus().interface()->isServiceRegistered("org.kde.kuiserver"))
			QSKIP("The desktop shows how far a copy is, so that is not a window of this program");
		Folder f;
		const int many = 600;
		for (int i = 0; i < many; ++i)
			write(f("from/" + QString::number(i)));
		QDir().mkpath(f("to"));
		const auto there = [&f] {
			return int(QDir(f("to/from")).entryList(QDir::Files).size());
		};
		QPointer<QPushButton> pause;
		{
			Shown w(url(f())), second(url(f()));
			w.choose({"from"});
			w.run("copy");
			w->go(url(f("to")));
			w.wait();
			w.run("paste");
			QTRY_VERIFY(pause = [] {
				for (const QWidget *x : QApplication::topLevelWidgets()) {
					for (auto *b : x->findChildren<QPushButton *>()) {
						if (x->inherits("KWidgetJobTrackerPrivate::ProgressWidget") && b->text() == "&Pause")
							return b;
					}
				}
				return static_cast<QPushButton *>(nullptr);
			}());
			pause->click();
			QTRY_VERIFY(pause->isVisible());
			w.run("undo");	// it doesn't wait for long, and forgets it then
			QTRY_VERIFY(w->pane()->notice()->text().contains("not done yet"));
			w.run("quit");
			QTRY_VERIFY(!w.w && !second.w);
			QVERIFY(Window::all().isEmpty());
		}
		QVERIFY2(there() < many, "The copy was too quick for this test");
		QVERIFY(pause);
		pause->click();
		QTRY_COMPARE_WITH_TIMEOUT(there(), many, 60000);
	}

	void aDeletionGoesOnWithoutTheWindow()
	{
		Folder f;
		for (int i = 0; i < 600; ++i)
			write(f("old/" + QString::number(i)));
		Shown w(url(f()));
		w.choose({"old"});
		w.run("delete");
		QTRY_VERIFY(QApplication::activeModalWidget());
		QVERIFY(!w->close());	// not before the question has an answer
		w.confirm();
		QVERIFY(w->close());
		QVERIFY(Window::all().isEmpty());
		QTRY_VERIFY_WITH_TIMEOUT(!QFile::exists(f("old")), 60000);
		QTRY_VERIFY(!w.w);
	}

	void sideBySide()
	{
		Folder f;
		write(f("left/a.txt"), "A");
		QDir().mkpath(f("right"));
		Shown w(url(f("left")));
		w.key(Qt::Key_F3);
		w.wait();
		QVERIFY(w->tab()->other());
		w->go(url(f("right")));
		w.wait();
		w->tab()->other()->setFocus();
		QTRY_COMPARE(w->pane()->url(), url(f("left")));
		w.choose({"a.txt"});
		w.key(Qt::Key_F5, Qt::ShiftModifier);
		QTRY_COMPARE_WITH_TIMEOUT(read(f("right/a.txt")), "A", 10000);
		QTRY_VERIFY_WITH_TIMEOUT(w->tab()->other()->model()->find(url(f("right/a.txt"))).isValid(), 10000);
		// The same folder on both sides
		w->tab()->other()->go(url(f("left")));
		QTRY_VERIFY(!w->tab()->other()->model()->isBusy());
		Asked asked;
		w.choose({"a.txt"});
		w.key(Qt::Key_F6, Qt::ShiftModifier);	// it is there already
		w.key(Qt::Key_F5, Qt::ShiftModifier);
		QTRY_COMPARE_WITH_TIMEOUT(QDir(f("left")).entryList(QDir::Files).size(), 2, 10000);
		QTest::qWait(300);
		QVERIFY2(asked.texts.isEmpty(), qPrintable(asked.texts.join('|')));
		w.key(Qt::Key_F3);
		QVERIFY(!w->tab()->other());
		QCOMPARE(w->pane()->url(), url(f("left")));
	}

	void searching()
	{
		Folder f;
		write(f("deep/er/Report one.txt"), "needle");
		write(f("report two.txt"), "hay");
		write(f("other.txt"), "needle here");
		Shown w(url(f()));
		w.key(Qt::Key_F, Qt::ControlModifier);
		auto *field = qobject_cast<QLineEdit *>(QApplication::focusWidget());
		QVERIFY(field);
		QTest::keyClicks(field, "report");
		QTRY_COMPARE(names(w->pane()->model()), QStringList({"report two.txt"}));	// at once, in this folder
		QTest::keyClick(field, Qt::Key_Return);
		QTRY_COMPARE_WITH_TIMEOUT(names(w->pane()->model()), QStringList({"Report one.txt", "report two.txt"}), 15000);
		QVERIFY(w->pane()->isSearch());
		QCOMPARE(w->pane()->view()->mode(), FileView::Details);
		QCOMPARE(w->pane()->folder(), url(f()));
		QCOMPARE(w->pane()->model()->index(0, FolderModel::Where).data().toString(), QString(f("deep/er")).replace(s_home, "~"));
		w->resize(760, 600);	// beside another window the names stay readable
		auto *table = qobject_cast<QTreeView *>(w->pane()->view()->view());
		QTRY_VERIFY(table->columnWidth(FolderModel::Name) > 20 * w->fontMetrics().averageCharWidth());
		QTest::keyClick(field, Qt::Key_Escape);
		w.wait();
		QCOMPARE(w->pane()->url(), url(f()));
		QCOMPARE(w->pane()->model()->rowCount(), 3);
		QCOMPARE(w->pane()->view()->mode(), FileView::Tiles);

		// In the contents
		w.key(Qt::Key_F, Qt::ControlModifier);
		for (QToolButton *b : w->pane()->findChildren<QToolButton *>()) {
			if (b->text() == "In contents")
				b->click();
		}
		QTest::keyClicks(field, "needle");
		QTest::keyClick(field, Qt::Key_Return);
		QTRY_COMPARE_WITH_TIMEOUT(names(w->pane()->model()), QStringList({"other.txt", "Report one.txt"}), 15000);
		// Text with a meaning in addresses and in patterns
		w->pane()->endSearch();
		write(f("100% [new] & #1.txt"));
		w.wait();
		w.key(Qt::Key_F, Qt::ControlModifier);
		field->clear();
		for (QToolButton *b : w->pane()->findChildren<QToolButton *>()) {
			if (b->text() == "In contents")
				b->setChecked(false);
		}
		QTest::keyClicks(field, "% [new] & #1");
		QTest::keyClick(field, Qt::Key_Return);
		QTRY_COMPARE_WITH_TIMEOUT(names(w->pane()->model()), QStringList({"100% [new] & #1.txt"}), 15000);
	}

	void whatWasFoundCanBeRenamedAndDeleted()
	{
		Folder f;
		for (const char *n : {"a/same.txt", "b/same.txt", "c/same.txt"})
			write(f(n), n);
		Shown w(url(f()));
		w.key(Qt::Key_F, Qt::ControlModifier);
		QTest::keyClicks(w->pane()->field(), "same");
		QTest::keyClick(w->pane()->field(), Qt::Key_Return);
		const FolderModel *m = w->pane()->model();
		QTRY_COMPARE_WITH_TIMEOUT(m->rowCount(), 3, 15000);
		w->pane()->view()->setFocus();
		w->pane()->view()->choose({url(f("b/same.txt"))});
		w.key(Qt::Key_Delete);
		QTRY_COMPARE_WITH_TIMEOUT(m->rowCount(), 2, 10000);
		QVERIFY(!m->find(url(f("b/same.txt"))).isValid() && !QFile::exists(f("b/same.txt")));
		w->pane()->rename(m->item(m->find(url(f("a/same.txt")))), "new.txt");
		QTRY_COMPARE_WITH_TIMEOUT(names(m), QStringList({"new.txt", "same.txt"}), 10000);
		QCOMPARE(read(f("a/new.txt")), "a/same.txt");
	}

	/** KIO tells the list of a folder on a server about a new name. Told twice, the file would be there twice. */
	void onlyASearchHasToBeToldOfANewName()
	{
		Folder f;
		write(f("a.txt"));
		Shown w(url(f()));
		w.choose({"a.txt"});
		w.key(Qt::Key_Delete);
		QTRY_VERIFY_WITH_TIMEOUT(f.list().isEmpty(), 15000);
		w->go(QUrl("trash:/"));	// not a folder on this computer either
		FolderModel *m = w->pane()->model();
		QTRY_VERIFY_WITH_TIMEOUT(m->rowCount(), 15000);
		const QUrl from = m->item(m->index(0, 0)).url();
		m->renamed(from, QUrl("trash:/new"));
		QVERIFY(m->find(from).isValid());
	}

	void aProgramThatPretendsDoesNotJustOpen()
	{
		Folder f;
		write(f("statement.pdf"), "\x7F" "ELF....");
		Shown w(url(f()));
		w.choose({"statement.pdf"});
		w.key(Qt::Key_Return);
		QTRY_VERIFY2(w->pane()->notice()->text().contains("this is a program for Linux"), qPrintable(w->pane()->notice()->text()));
		QTRY_VERIFY2(w->details()->words().contains("this is a program for Linux"), qPrintable(w->details()->words()));
		// On a server it goes by the name
		const KFileItem there(QUrl("sftp://server.example/invoice.pdf.exe"), "application/octet-stream", S_IFREG | 0644);
		w->open({there});
		QVERIFY2(w->pane()->notice()->text().contains("ends in “.exe”"), qPrintable(w->pane()->notice()->text()));
		w->details()->show({there}, {}, {});
		QTRY_VERIFY2(w->details()->words().contains("ends in “.exe”"), qPrintable(w->details()->words()));
		// Also as one of many
		for (int i = 0; i < 9; ++i)
			write(f(QString("%1.txt").arg(i)));
		w.wait();
		QTRY_COMPARE_WITH_TIMEOUT(w->pane()->model()->rowCount(), 10, 10000);
		Asked asked;	// which program to open them with, if it comes to that
		w->pane()->view()->chooseAll();
		w.run("open");
		QVERIFY2(w->pane()->notice()->text().contains("10 files at once"), qPrintable(w->pane()->notice()->text()));
		for (QToolButton *b : w->pane()->notice()->findChildren<QToolButton *>()) {
			if (b->text() == "Open them")
				b->click();
		}
		QVERIFY2(w->pane()->notice()->text().contains("this is a program for Linux"), qPrintable(w->pane()->notice()->text()));
	}

	void theDetails()
	{
		Folder f;
		write(f("abc.txt"), "abc");
		write(f("<b>bold &amp; more.txt"), "<i>text</i>");
		Shown w(url(f()));
		QTRY_VERIFY2(w->details()->words().contains(u"2 files, 14\u00A0bytes"_s), qPrintable(w->details()->words()));
		w.choose({"abc.txt"});
		QTRY_VERIFY2(w->details()->words().contains(u"3\u00A0bytes"_s), qPrintable(w->details()->words()));
		const QString expected = canCopy() ? "The same as the checksum that you copied" : "ba7816bf 8f01cfea";
		QApplication::clipboard()->setText("BA7816BF8F01CFEA414140DE5DAE2223B00361A396177A9CB410FF61F20015AD  abc.txt");
		for (QPushButton *b : w->details()->findChildren<QPushButton *>()) {
			if (b->text() == "SHA-256")
				b->click();
		}
		QTRY_VERIFY2(w->details()->words().contains(expected), qPrintable(w->details()->words()));
		w->pane()->view()->chooseAll();
		QTRY_VERIFY2(w->details()->words().contains("2 chosen"), qPrintable(w->details()->words()));
		w->pane()->view()->choose({url(f("<b>bold &amp; more.txt"))});
		QTRY_VERIFY2(w->details()->words().contains("<b>bold &amp; more.txt") && w->details()->words().contains("<i>text</i>"), qPrintable(w->details()->words()));
		for (const QLabel *l : w->findChildren<QLabel *>())
			QVERIFY2(l->textFormat() == Qt::PlainText || l->text().isEmpty() || !w->details()->isAncestorOf(l), qPrintable(l->text()));
		const QString tip = w->pane()->view()->selection()->currentIndex().data(Qt::ToolTipRole).toString();
		QVERIFY2(tip.contains("&lt;b&gt;bold"), qPrintable(tip));
	}

	void theQuickLook()
	{
		Folder f;
		write(f("a notes.txt"), "First line\n\u202Ehidden\n");
		write(f("b nothing.bin"), QByteArray("\0\1\2", 3));
		QImage red(400, 200, QImage::Format_RGB32);
		red.fill(Qt::red);
		red.save(f("c red.png"));
		{
			QPdfWriter pdf(f("d two pages.pdf"));
			QPainter p(&pdf);
			p.drawPoint(0, 0);
			pdf.newPage();
			p.fillRect(0, 0, 90000, 90000, Qt::blue);
		}
		QDir(f("")).mkdir("e folder");
		Shown w(url(f("")));
		w.choose({"a notes.txt"});
		w->pane()->setFocus();
		w.key(Qt::Key_Space);
		Quick *q = w->quickLook();
		QVERIFY(q && q->isVisible());
		QVERIFY(waitForKeys(q));
		auto *text = q->findChild<QPlainTextEdit *>();
		QTRY_VERIFY(text->isVisible());
		QVERIFY2(text->toPlainText().startsWith("First line\n\uFFFDhidden"), qPrintable(text->toPlainText()));
		const auto inside = [q] {
			auto *what = q->findChild<QStackedWidget *>();
			return what->grab().toImage().pixelColor(what->rect().center());
		};
		const auto press = [q](Qt::Key key) {
			QTest::keyClick(q, key);
			QTest::qWait(80);
		};

		// The arrows go to the next file in the folder, and the window stays
		press(Qt::Key_Right);
		QTRY_COMPARE(q->item().text(), QString("b nothing.bin"));
		QTRY_VERIFY(!text->isVisible());
		press(Qt::Key_Left);
		QTRY_COMPARE(q->item().text(), QString("a notes.txt"));
		QTRY_VERIFY(text->isVisible());
		w->pane()->view()->setMode(FileView::Details);
		press(Qt::Key_Down);
		QTRY_COMPARE(q->item().text(), QString("b nothing.bin"));
		w->pane()->view()->setMode(FileView::Tiles);
		if (!Previews::sandbox(Previews::program).isEmpty()) {
			w.choose({"c red.png"});
			QTRY_COMPARE(q->item().text(), QString("c red.png"));
			QTRY_COMPARE_WITH_TIMEOUT(inside(), QColor(Qt::red), 20000);
			w.choose({"d two pages.pdf"});
			QTRY_COMPARE_WITH_TIMEOUT(inside(), QColor(Qt::white), 20000);
			press(Qt::Key_PageDown);
			QCOMPARE(q->page(), 1);
			QTRY_COMPARE_WITH_TIMEOUT(inside(), QColor(Qt::blue), 20000);
			press(Qt::Key_PageDown);
			QCOMPARE(q->page(), 1);	// it was the last one
			press(Qt::Key_PageUp);
			QTRY_COMPARE_WITH_TIMEOUT(inside(), QColor(Qt::white), 20000);
		}
		w.choose({"e folder"});
		QTRY_COMPARE(q->item().text(), QString("e folder"));
		press(Qt::Key_Return);	// opens it
		QVERIFY(!q->isVisible());
		w.wait();
		QCOMPARE(w->pane()->url().fileName(), QString("e folder"));

		w->pane()->back();
		w.wait();
		w->activateWindow();
		QVERIFY(waitForKeys(w.w));
		w.choose({"a notes.txt"});
		w.run("quick");
		QVERIFY(waitForKeys(q));
		press(Qt::Key_Space);
		QVERIFY(!q->isVisible());

		// A space in a name is a space
		w->activateWindow();
		QVERIFY(waitForKeys(w.w));
		w.run("rename");
		QTRY_VERIFY(qobject_cast<QLineEdit *>(QApplication::focusWidget()));
		w.key(Qt::Key_Space);
		QVERIFY(!q->isVisible());
		w.key(Qt::Key_Escape);
	}

	void theTerminal()
	{
		if (!QFile::exists(Terminal::plugin) || !QFile::exists(QLibraryInfo::path(QLibraryInfo::PluginsPath) + "/kf6/parts/konsolepart.so"))
			QSKIP("Konsole or the plugin with the terminal is not installed");
		Folder f;
		write(f("a.txt"));
		QDir().mkpath(f("it's a \"folder\""));
		Shown w(url(f()));
		w.choose({"a.txt"});
		w.key(Qt::Key_F4);
		QVERIFY(w->terminal());
		QTRY_VERIFY(w->terminal()->isAncestorOf(QApplication::focusWidget()));
		QTest::qWait(500);
		w.key(Qt::Key_Delete);	// belongs to the shell
		w.key(Qt::Key_Delete, Qt::ShiftModifier);
		w.key(Qt::Key_X, Qt::ControlModifier);
		QTest::qWait(300);
		QVERIFY(QFile::exists(f("a.txt")));
		QVERIFY(!QApplication::activeModalWidget());
		const QMimeData *copied = QApplication::clipboard()->mimeData();	// none while it is empty
		QVERIFY(!copied || !KIO::isClipboardDataCut(copied));
		QCOMPARE(w->terminal()->running(), QString());
		w->go(url(f("it's a \"folder\"")));	// the shell goes along
		w.wait();
		QTest::qWait(500);
		QTest::keyClicks(QApplication::focusWidget() && w->terminal()->isAncestorOf(QApplication::focusWidget()) ? QApplication::focusWidget() : w->terminal()->focusProxy(), "touch here; exit\r");
		QTRY_VERIFY_WITH_TIMEOUT(QFile::exists(f("it's a \"folder\"/here")), 10000);
		QTRY_VERIFY_WITH_TIMEOUT(!w->terminal(), 10000);
	}

	void otherProgramsAskForFiles()
	{
		Folder f;
		write(f("a/one.txt"));
		write(f("b/two.txt"));
		if (!QDBusConnection::sessionBus().isConnected())
			QSKIP("there is no session bus");
		QObject owner;
		new FileManager1(&owner);
		const int before = int(Window::all().size());
		QDBusMessage call = QDBusMessage::createMethodCall("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1", "ShowItems");
		call << QStringList({url(f("a/one.txt")).toString(), url(f("b/two.txt")).toString()}) << QString();
		QDBusConnection::sessionBus().asyncCall(call);
		QTRY_COMPARE(int(Window::all().size()), before + 2);
		QTRY_COMPARE(Window::all().last()->pane()->view()->chosen().value(0).name(), "two.txt");
		QDBusConnection::sessionBus().asyncCall(call);	// they are there already
		QTest::qWait(500);
		QCOMPARE(int(Window::all().size()), before + 2);
		QDBusInterface wrong("org.freedesktop.FileManager1", "/org/freedesktop/FileManager1", "org.freedesktop.FileManager1");
		wrong.asyncCall("ShowItems", QStringList({"", "nonsense", "javascript:alert(1)"}), "");
		QTest::qWait(300);
		QCOMPARE(int(Window::all().size()), before + 2);
		for (Window *w : Window::all())
			w->close();
	}

	void theViewStays()
	{
		Folder f;
		write(f("a"));
		{
			Shown w(url(f()));
			w.key(Qt::Key_2, Qt::ControlModifier);
			w.run("hidden");
			w->pane()->view()->sort(FolderModel::Size, Qt::DescendingOrder);
			Q_EMIT w->pane()->view()->sorted(FolderModel::Size, Qt::DescendingOrder);
			w.run("larger");
		}
		Shown w(url(f()));
		QCOMPARE(w->pane()->view()->mode(), FileView::Details);
		QVERIFY(w->pane()->model()->showsHidden());
		QCOMPARE(w->pane()->model()->sortColumn(), int(FolderModel::Size));
		QCOMPARE(w->pane()->view()->zoom(), 1);
		QVERIFY(w->action("table")->isChecked());
		QVERIFY(w->action("reverse")->isChecked());
	}

	void theFirstPage()
	{
		Settings().setValue("details", true);
		const QStringList mine = {"Documents", "Downloads"};
		for (const QString &name : mine)
			QDir().mkpath(s_home + '/' + name);
		write(s_home + "/Documents/plan.txt", "a needle");
		write(s_home + "/Documents/list.txt");
		int second = 0;
		QString recent;	// KRecentDocument::add() leaves out what is in /tmp, as this home folder is
		for (int i = 0; i < 9; ++i)
			write(s_home + QString("/Documents/older %1.txt").arg(i));
		for (const char *name : {"older 0", "older 1", "older 2", "older 3", "older 4", "older 5", "older 6", "older 7", "older 8", "gone", "plan"})
			recent += QString("<bookmark href='%1' added='2025-01-02T03:04:05Z' modified='2026-01-02T03:04:%2Z' visited='2026-01-02T03:04:%2Z'><info><metadata owner='http://freedesktop.org'>"
							  "<mime:mime-type type='text/plain'/><bookmark:applications><bookmark:application name='test' exec='test' modified='2026-01-02T03:04:05Z' count='1'/></bookmark:applications>"
							  "</metadata></info></bookmark>").arg(url(s_home + "/Documents/" + name + ".txt").toString()).arg(++second, 2, 10, QChar('0'));
		write(QStandardPaths::writableLocation(QStandardPaths::GenericDataLocation) + "/recently-used.xbel",
			  QString("<xbel version='1.0' xmlns:bookmark='http://www.freedesktop.org/standards/desktop-bookmarks' xmlns:mime='http://www.freedesktop.org/standards/shared-mime-info'>%1</xbel>").arg(recent).toUtf8());
		Folder f;
		write(f("a.txt"));
		Shown w(url(f()));
		w.choose({"a.txt"});
		w->resize(1120, 680);
		w->pane()->setFocus();
		w.run("start");
		QVERIFY(w->pane()->isStart());
		QVERIFY(w->pane()->view()->isHidden() && w->pane()->start()->isVisible());
		QVERIFY(w->pane()->start()->hasFocus());
		QCOMPARE(w->windowTitle(), "This computer");
		const auto words = [&] {
			return w->pane()->start()->words();
		};
		QTRY_VERIFY2(words().contains("Documents: 11 items") && words().contains("Downloads: Empty"), qPrintable(words().join('|')));
		QVERIFY2(words().contains("plan.txt") && !words().contains("gone.txt"), qPrintable(words().join('|')));
		QVERIFY2(words().indexOf("plan.txt") < words().indexOf("older 8.txt") && !words().contains("older 0.txt"), qPrintable(words().join('|')));
		QVERIFY2(!words().filter("System disk: ").isEmpty() && words().first().endsWith(" free"), qPrintable(words().join('|')));
		// What was chosen before is not chosen any more, and nothing here can be made or changed
		QTest::qWait(60);
		QVERIFY(w->pane()->view()->chosen().isEmpty());
		for (const char *name : {"new-folder", "cut", "copy", "paste", "rename", "trash", "delete", "details", "up"})
			QVERIFY2(!w->action(name)->isEnabled(), name);
		QVERIFY(!w->details()->isVisible());

		// Into a folder, and back
		for (QAbstractButton *b : w->pane()->start()->findChildren<QAbstractButton *>()) {
			if (b->text() == "Documents")
				b->click();
		}
		w.wait();
		QCOMPARE(w->pane()->url(), url(s_home + "/Documents"));
		QVERIFY(w->pane()->view()->isVisible() && w->details()->isVisible() && w->action("new-folder")->isEnabled());
		QVERIFY(w->pane()->isAncestorOf(QApplication::focusWidget()));
		w.key(Qt::Key_Left, Qt::AltModifier);
		QVERIFY(w->pane()->isStart());
		w->pane()->reload();
		QVERIFY(w->pane()->isStart());

		// The search looks through all files of the user, and leads back
		w.key(Qt::Key_F, Qt::ControlModifier);
		QCOMPARE(QApplication::focusWidget(), w->pane()->field());
		QTest::keyClicks(w->pane()->field(), "plan");
		QTest::keyClick(w->pane()->field(), Qt::Key_Return);
		QTRY_VERIFY_WITH_TIMEOUT(names(w->pane()->model()).contains("plan.txt"), 15000);
		QTest::keyClick(w->pane()->field(), Qt::Key_Escape);
		QVERIFY(w->pane()->isStart());

		// Folders beside it and from it
		w->openTab(Start::url());
		QCOMPARE(w->tabs(), 2);
		w.run("split");
		w.wait();
		QCOMPARE(w->pane()->url(), url(s_home));
		QVERIFY(w->tab()->other()->isStart());
		w->closeTab(1);
		w->go(url(f()));
		w.wait();
		QCOMPARE(w->pane()->model()->rowCount(), 1);
	}

	void aNarrowWindow()
	{
		Folder f;
		Shown w(url(f()));
		w->resize(1120, 680);
		QTRY_VERIFY(w->details()->isVisible());
		w->resize(700, 500);
		QTRY_VERIFY(!w->details()->isVisible());
		QVERIFY(w->places()->isVisible());
		w->resize(500, 400);
		QTRY_VERIFY(!w->places()->isVisible());
		QVERIFY2(w->width() == 500, qPrintable(QString::number(w->width())));
		QVERIFY(!w->pane()->field()->isVisible());	// there is no room for it, until someone searches
		w.key(Qt::Key_F, Qt::ControlModifier);
		QVERIFY(w->pane()->field()->isVisible() && w->pane()->field()->hasFocus());
		QTest::keyClick(w->pane()->field(), Qt::Key_Escape);
		QTRY_VERIFY(!w->pane()->field()->isVisible());
		w.key(Qt::Key_F11);	// opens in a narrow window as well, if someone wants that
		QTRY_VERIFY(w->details()->isVisible());
		w->resize(1120, 680);
		QTRY_VERIFY(w->places()->isVisible());
	}

	void dropping()
	{
		Folder f;
		write(f("a.txt"));
		QDir().mkpath(f("folder"));
		Shown w(url(f()));
		QWidget *port = w->pane()->view()->view()->viewport();
		const auto send = [&](const QString &file, const QString &on, Qt::KeyboardModifiers with) {
			QMimeData data;
			data.setUrls({url(file)});
			const QModelIndex i = on.isEmpty() ? QModelIndex() : w->pane()->model()->find(url(on));
			const QPoint where = i.isValid() ? w->pane()->view()->view()->visualRect(i).center() : QPoint(port->width() - 4, port->height() - 4);
			QDragEnterEvent enter(where, Qt::CopyAction | Qt::MoveAction, &data, Qt::LeftButton, with);
			QCoreApplication::sendEvent(port, &enter);
			QDragMoveEvent move(where, Qt::CopyAction | Qt::MoveAction, &data, Qt::LeftButton, with);
			QCoreApplication::sendEvent(port, &move);
			QDragLeaveEvent leave;
			QCoreApplication::sendEvent(port, &leave);
			return move.isAccepted();
		};
		QVERIFY(send(f("a.txt"), f("folder"), {}));
		QVERIFY(!send(f("a.txt"), {}, {}));	// it is there already
		QVERIFY(send(f("a.txt"), {}, Qt::ControlModifier));	// a copy
		QVERIFY(!send(f("a.txt"), {}, Qt::ShiftModifier));	// it cannot be moved to where it is
		QVERIFY(!send(f("folder"), f("folder"), {}));
		QVERIFY(send(s_home + "/secret", {}, {}));
		w.key(Qt::Key_2, Qt::ControlModifier);
		port = w->pane()->view()->view()->viewport();
		QTest::qWait(60);
		QVERIFY(send(f("a.txt"), f("folder"), {}));
		QVERIFY(!send(f("a.txt"), {}, {}));

		// The copy beside the original gets a new name without a question
		Asked asked;
		QMimeData data;
		data.setUrls({url(f("a.txt"))});
		const QPoint free(port->width() - 4, port->height() - 4);
		QDragEnterEvent enter(free, Qt::CopyAction | Qt::MoveAction, &data, Qt::LeftButton, Qt::ControlModifier);	// Qt drops nothing without it
		QCoreApplication::sendEvent(port, &enter);
		QDropEvent drop(free, Qt::CopyAction | Qt::MoveAction, &data, Qt::LeftButton, Qt::ControlModifier);
		drop.setDropAction(Qt::CopyAction);
		QCoreApplication::sendEvent(port, &drop);
		QTRY_COMPARE_WITH_TIMEOUT(f.list().size(), 3, 10000);
		QTest::qWait(300);
		QVERIFY2(asked.texts.isEmpty(), qPrintable(asked.texts.join('|')));
		QVERIFY(QFile::exists(f("a.txt")));
	}

	void theMenus()
	{
		Folder f;
		write(f("a.txt"), "text");
		QDir().mkpath(f("folder"));
		Shown w(url(f()));
		w.choose({"a.txt"});
		std::unique_ptr<QMenu> menu(w->menu(true));
		for (const char *name : {"cut", "copy", "copy-path", "rename", "trash", "properties"})
			QVERIFY2(menu->actions().contains(w->action(name)) && w->action(name)->isEnabled(), name);
		QVERIFY(!menu->actions().contains(w->action("show-folder")));	// it is what the window shows
		w.choose({"folder"});
		menu.reset(w->menu(true));
		for (const char *name : {"open", "open-tab", "terminal-here"})
			QVERIFY2(menu->actions().contains(w->action(name)), name);
		w->pane()->view()->selection()->clear();
		menu.reset(w->menu(false));
		QVERIFY(menu->actions().contains(w->action("terminal-here")));
		menu.reset();
		w.run("copy-path");
		QCOMPARE(QApplication::clipboard()->text(), f());
		for (const QToolButton *b : w->findChildren<QToolButton *>())
			QVERIFY2(!b->isVisible() || qobject_cast<QLineEdit *>(b->parent()) || !b->toolTip().isEmpty() || !b->text().isEmpty() || !b->accessibleName().isEmpty(), qPrintable(QString("A button in %1 has no name").arg(b->parent()->metaObject()->className())));
		QCOMPARE(w->action("new-folder")->text(), u"New folder …"_s);
		// A shortcut that two actions share does nothing
		QHash<QString, QString> keys;
		for (const QAction *a : w->findChildren<QAction *>()) {
			QVERIFY2(!a->text().contains(QRegularExpression("[\\x{80}-\\x{9f}]")), qPrintable(a->text() + " was read in the wrong encoding"));
			if (a->objectName().isEmpty() || a->parent() != w.w)
				continue;
			for (const QKeySequence &k : a->shortcuts()) {
				QVERIFY2(!keys.contains(k.toString()), qPrintable(k.toString() + ": " + a->objectName() + ", " + keys.value(k.toString())));
				keys.insert(k.toString(), a->objectName());
			}
		}
	}

	void foldersOfOtherComputers()
	{
		QCOMPARE(Network::address(u" \\\\PC\\My photos#1 "_s), QUrl("smb://pc/My%20photos%231"));
		QCOMPARE(Network::address("192.168.1.20/Photos"), QUrl("smb://192.168.1.20/Photos"));
		QCOMPARE(Network::address("sftp://server/folder"), QUrl("sftp://server/folder"));
		for (const char *wrong : {"", "\\\\", "a b\\c", "file:///etc", "https://example.com/", "javascript://x/", "smb://"})
			QVERIFY2(Network::address(wrong).isEmpty(), wrong);
		const QUrl plain("smb://pc/photos");
		QCOMPARE(Network::withName(plain), plain);
		Network::rememberName(QUrl("smb://ann%40home@pc/photos"));
		QCOMPARE(Network::withName(QUrl("smb://pc/music")), QUrl("smb://ann%40home@pc/music"));
		QCOMPARE(Network::withName(QUrl("smb://bob@pc/music")), QUrl("smb://bob@pc/music"));
		QCOMPARE(Network::withName(QUrl("smb://other/music")), QUrl("smb://other/music"));
		QCOMPARE(Network::withName(QUrl("smb:/")), QUrl("smb:/"));
	}

	void anAddressIsTypedOverTheOldOne()
	{
		Window window(QUrl::fromLocalFile(QDir::homePath()));
		window.show();
		auto *line = window.findChild<KUrlNavigator *>()->editor()->lineEdit();
		window.findChild<QAction *>(u"address"_s)->trigger();
		QVERIFY(!line->text().isEmpty());
		QCOMPARE(line->selectedText(), line->text());
	}

	void aCopyThatWasCutOff()
	{
		Folder f;
		write(f("from/film.mkv"), QByteArray(5000, 'x'));
		write(f("from/song.mp3"), QByteArray(5000, 'x'));
		QVERIFY(QDir().mkpath(f("to")));
		const QUrl to = url(f("to"));
		Unfinished::began(url(f("from/film.mkv")), url(f("to/film.mkv")));
		Unfinished::began(url(f("from/song.mp3")), url(f("to/song.mp3")));
		Unfinished::began(url(f("from")), url(f("to/from")));	// folders are made, not written
		write(f("to/film.mkv"), QByteArray(2000, 'x'));
		write(f("to/song.mp3"), QByteArray(5000, 'x'));
		QCOMPARE(Unfinished::in(to), QStringList());	// while it is being written
		QCOMPARE(Settings().value("unfinished").toStringList().size(), 2);
		Unfinished::forTests();	// the power went, and the program starts again
		QCOMPARE(Unfinished::in(url(f("from"))), QStringList());
		QCOMPARE(Unfinished::in(to), QStringList{u"film.mkv"_s});
		QCOMPARE(Unfinished::in(url(f("to/"))), QStringList{u"film.mkv"_s});	// it is said until something is done about it
		QCOMPARE(Settings().value("unfinished").toStringList().size(), 1);	// the whole song is forgotten

		Window window(to);
		window.show();
		QTRY_VERIFY(window.pane()->notice()->isVisible());
		QVERIFY2(window.pane()->notice()->text().contains(u"“film.mkv” is not complete"_s), qPrintable(window.pane()->notice()->text()));

		write(f("to/film.mkv"), QByteArray(5000, 'x'));	// copied again
		QCOMPARE(Unfinished::in(to), QStringList());
		QVERIFY(!Settings().contains("unfinished"));

		// Over a file that is there, the bytes go to another name, and the old file stays whole
		write(f("to/old.mkv"), QByteArray(3000, 'o'));
		{
			QFile old(f("to/old.mkv"));	// a stick from another time zone
			QVERIFY(old.open(QIODevice::ReadWrite));
			QVERIFY(old.setFileTime(QDateTime::currentDateTime().addSecs(3 * 3600), QFileDevice::FileModificationTime));
		}
		Unfinished::began(url(f("from/film.mkv")), url(f("to/old.mkv")));
		write(f("to/old.mkv.part"), QByteArray(100, 'x'));	// from another computer, it is made when the first bytes come
		Unfinished::forTests();
		QCOMPARE(Unfinished::in(to), QStringList{u"old.mkv.part"_s});
		QVERIFY(QFile::remove(f("to/old.mkv.part")));
		QCOMPARE(Unfinished::in(to), QStringList());	// the old file is smaller than the new one, and whole
		QVERIFY(!Settings().contains("unfinished"));
		QVERIFY(Nearby::isQuiet(f("from/film.mkv")));	// not what security mode writes
		QVERIFY(!Nearby::isQuiet(f("none")));
		write(f("state"), "{\"mode\": false, \"skip\": [\"firewall\"]}");
		QVERIFY(!Nearby::isQuiet(f("state")));
		write(f("state"), "{\"mode\": true, \"skip\": [\"firewall\"]}");
		QVERIFY(Nearby::isQuiet(f("state")));

		// A new name that already has its first bytes when the note is written
		write(f("to/c.mkv"), QByteArray(1000, 'x'));
		Unfinished::began(url(f("from/film.mkv")), url(f("to/c.mkv")));
		Unfinished::forTests();
		QCOMPARE(Unfinished::in(to), QStringList());	// cut at that moment, it looks like an old file: better silent than wrong
		Unfinished::began(url(f("from/film.mkv")), url(f("to/c.mkv")));
		write(f("to/c.mkv"), QByteArray(2000, 'x'));
		Unfinished::forTests();
		QCOMPARE(Unfinished::in(to), QStringList{u"c.mkv"_s});
		QVERIFY(QFile::remove(f("to/c.mkv")));
		QCOMPARE(Unfinished::in(to), QStringList());

		// A stick that is pulled out ends the copy with an error. The half is on it when it comes back
		QString stick = Unfinished::began(url(f("from/film.mkv")), url(f("to/a.mkv")));
		write(stick, QByteArray(100, 'x'));
		Unfinished::ended(stick, Unfinished::End::Failed);
		QCOMPARE(Unfinished::in(to), QStringList{u"a.mkv"_s});
		stick = Unfinished::began(url(f("from/film.mkv")), url(f("to/b.mkv")));
		write(stick, QByteArray(5000, 'x'));
		Unfinished::ended(stick, Unfinished::End::Next);
		QVERIFY(QFile::remove(f("to/a.mkv")));
		QCOMPARE(Unfinished::in(to), QStringList());
		QVERIFY(!Settings().contains("unfinished"));

		auto *job = KIO::copy(url(f("from/film.mkv")), url(f("to/other.mkv")), KIO::HideProgressInfo);
		Unfinished::watch(job);
		QVERIFY(job->exec());
		QVERIFY(!Settings().contains("unfinished"));
	}

	void computersNearby()
	{
		QTcpServer shares;
		QVERIFY(shares.listen(QHostAddress::LocalHost));
		QUdpSocket names;
		QVERIFY(names.bind(QHostAddress::LocalHost));
		const auto line = [](const char *name, char kind, char flags) {
			return QByteArray(name).leftJustified(15, ' ') + kind + flags + '\0';
		};
		const QByteArray answer = QByteArray(56, 'x') + '\3' + line("HOME", 0, char(0x84)) + line("ANNAS-PC", 0x20, 4) + line("ANNAS-PC", 0, 4);
		connect(&names, &QUdpSocket::readyRead, &names, [&names, &answer] {
			QByteArray asked(names.pendingDatagramSize(), 0);
			QHostAddress from;
			quint16 port;
			names.readDatagram(asked.data(), asked.size(), &from, &port);
			QCOMPARE(asked.size(), 50);
			names.writeDatagram(answer, from, port);
		});
		Nearby nearby;
		QSignalSpy found(&nearby, &Nearby::found), named(&nearby, &Nearby::named), finished(&nearby, &Nearby::finished);
		QList<QHostAddress> addresses;
		for (int i = 2; i < 200; ++i)
			addresses << QHostAddress(0x7f000000 + i);	// 127.0.0.2 and so on, where nothing listens
		addresses << QHostAddress(QHostAddress::LocalHost);
		nearby.look(addresses, shares.serverPort(), names.localPort());
		QVERIFY(finished.wait(10000));
		QCOMPARE(found.size(), 1);
		QCOMPARE(found.at(0).at(0).toString(), u"127.0.0.1"_s);
		QCOMPARE(named.size(), 1);
		QCOMPARE(named.at(0).at(1).toString(), u"ANNAS-PC"_s);
		Nearby alone;
		QSignalSpy end(&alone, &Nearby::finished);
		alone.look({});	// without a network
		QVERIFY(end.wait(10000));

		for (int size = 0; size < answer.size() - 1; ++size)
			QVERIFY(Nearby::name(answer.left(size)).isEmpty());
		QVERIFY(Nearby::name(QByteArray(56, 'x') + '\1' + line("a\nb", 0, 4)).isEmpty());
	}

	void aNetworkFolderIsKeptOnce()
	{
		PlacesModel places;
		const auto known = [&places](const QUrl &url) {
			int found = 0;
			for (int row = 0; row < places.rowCount(); ++row)
				found += places.url(places.index(row, 0)) == url;
			return found;
		};
		const QUrl folder("smb://ann@pc/photos");
		places.keep("photos", folder);
		QTRY_COMPARE(known(folder), 1);
		places.keep("photos", folder);
		QTest::qWait(200);
		QCOMPARE(known(folder), 1);
	}

	void aDiskWithALinuxSystemKeepsItsOwner()
	{
		QTemporaryDir disk;
		const QDir top(disk.path());
		QVERIFY(top.mkpath(u"Films/etc"_s));
		QVERIFY(!PlacesModel::hasSystem(disk.path()));
		QVERIFY(top.mkpath(u"@/etc"_s));	// as on a disk with Btrfs
		QVERIFY(QFile::link(u"../usr/lib/os-release"_s, top.filePath(u"@/etc/os-release"_s)));	// leads nowhere here
		QVERIFY(PlacesModel::hasSystem(disk.path()));
		QVERIFY(PlacesModel::hasSystem(top.filePath(u"@"_s)));
	}

	void disksInPlainWords()
	{
		const QString broken = PlacesModel::plain(u"An error occurred while accessing 'STICK', the system responded: The requested operation has failed: Error mounting /dev/sdb1 at /media/ada/STICK: wrong fs type, bad option, bad superblock on /dev/sdb1, missing codepage or helper program, or other error"_s);
		QVERIFY2(broken.startsWith("This disk can't be read."), qPrintable(broken));
		const QString locked = PlacesModel::plain(u"An error occurred while accessing 'STICK', the system responded: The requested operation has failed: Error unlocking /dev/sdb1: Failed to activate device: Incorrect passphrase."_s);
		QVERIFY2(locked.startsWith("That password is wrong."), qPrintable(locked));
		QCOMPARE(PlacesModel::plain(u"One or more files on this device are open within an application."_s), u"One or more files on this device are open within an application."_s);
	}
};

int main(int argc, char **argv)
{
	QTemporaryDir home;
	s_home = home.path();
	for (const char *name : {"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"})
		qunsetenv(name);
	qputenv("HOME", home.path().toUtf8());
	QApplication app(argc, argv);
	app.setApplicationName("files-test");
	app.setQuitOnLastWindowClosed(false);
	FilesTest test;
	return QTest::qExec(&test, argc, argv);
}

#include "files_test.moc"
