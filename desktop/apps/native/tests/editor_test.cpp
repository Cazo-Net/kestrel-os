/* Tests of the editor with real files, in a home folder of their own.
 * Run with -DTESTS=ON: editor-test, or editor-test NAME for one of them. */
#include "disk.h"
#include "finder.h"
#include "hidden.h"
#include "look.h"
#include "search.h"
#include "settings.h"
#include "shelf.h"
#include "side.h"
#include "terminal.h"
#include "tree.h"
#include "walk.h"
#include "window.h"

#include <KActionCollection>
#include <KTextEditor/Document>
#include <KTextEditor/Editor>
#include <KTextEditor/Message>
#include <KTextEditor/View>
#include <QAbstractButton>
#include <QApplication>
#include <QClipboard>
#include <QDBusConnection>
#include <QDBusConnectionInterface>
#include <QDBusVirtualObject>
#include <QDialog>
#include <QDir>
#include <QDropEvent>
#include <QInputDialog>
#include <QLibraryInfo>
#include <QLineEdit>
#include <QMenu>
#include <QMessageBox>
#include <QMimeData>
#include <QProcess>
#include <QStandardPaths>
#include <QStorageInfo>
#include <QTabBar>
#include <QTemporaryDir>
#include <QTest>
#include <QToolButton>
#include <QTreeView>
#include <QTreeWidget>

#include <csignal>
#include <sys/stat.h>
#include <unistd.h>

using namespace Qt::StringLiterals;
using KTextEditor::Cursor, KTextEditor::Document, KTextEditor::View;

static QString s_home;
static const int s_slow = std::max(1, qEnvironmentVariableIntValue("SLOW"));
static bool s_offscreen = false, s_raises = false;	// on Wayland, a program that nobody clicked in cannot bring a window to the front

static QUrl url(const QString &path)
{
	return QUrl::fromLocalFile(path);
}

static void write(const QString &path, const QByteArray &content = "x\n")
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

private:
	QTemporaryDir m_dir;
};

/** Do this with the next question, and note what it says. */
static QString s_asked;
static void answer(std::function<void(QDialog *)> then)
{
	s_asked.clear();
	auto *timer = new QTimer(qApp);
	QObject::connect(timer, &QTimer::timeout, qApp, [timer, then = std::move(then), tries = 0]() mutable {
		auto *dialog = qobject_cast<QDialog *>(QApplication::activeModalWidget());
		if (!dialog && ++tries < 400)
			return;
		timer->deleteLater();
		timer->stop();
		if (!dialog)
			return;
		if (auto *box = qobject_cast<QMessageBox *>(dialog))
			s_asked = box->text();
		else
			for (const auto *l : dialog->findChildren<QLabel *>())
				s_asked += l->text() + '\n';
		then(dialog);
	});
	timer->start(20);
}

static void press(QMessageBox::StandardButton button)
{
	answer([button](QDialog *d) {
		auto *box = qobject_cast<QMessageBox *>(d);
		if (box && box->button(button))
			box->button(button)->click();
		else
			d->reject();
	});
}

static void type(const QString &name)
{
	answer([name](QDialog *d) {
		if (auto *field = d->findChild<QLineEdit *>())
			field->setText(name);
		d->accept();
	});
}

/** Plays polkit, the part of the system that asks for the password. */
class Authority : public QDBusVirtualObject
{
public:
	Authority()
		: m_bus(QDBusConnection::connectToBus(QDBusConnection::SystemBus, "polkit"))
		, works(m_bus.registerService("org.freedesktop.PolicyKit1") && m_bus.registerVirtualObject("/org/freedesktop/PolicyKit1/Authority", this))
	{
	}
	~Authority() override
	{
		m_bus.unregisterService("org.freedesktop.PolicyKit1");
		QDBusConnection::disconnectFromBus("polkit");
	}
	QString introspect(const QString &) const override
	{
		return {};
	}
	bool handleMessage(const QDBusMessage &call, const QDBusConnection &) override
	{
		if (call.member() == u"RevokeTemporaryAuthorizationById") {
			back = call.arguments().value(0).toString();
			return m_bus.send(call.createReply());
		}
		if (call.member() != u"CheckAuthorization")
			return false;	// KDE's own library looks at polkit as soon as it is there
		asked = call.signature() + ' ' + call.arguments().value(1).toString();
		QDBusArgument answer;
		answer.beginStructure();
		const bool yes = then();
		answer << yes << false;
		answer.beginMap(QMetaType::fromType<QString>(), QMetaType::fromType<QString>());
		if (yes) {
			answer.beginMapEntry();
			answer << u"polkit.temporary_authorization_id"_s << u"tmpauthz1"_s;
			answer.endMapEntry();
		}
		answer.endMap();
		answer.endStructure();
		return m_bus.send(call.createReply(QVariant::fromValue(answer)));
	}

private:
	QDBusConnection m_bus;

public:
	const bool works;
	std::function<bool()> then;	// what the user does, and whether it was the right password
	QString asked, back;
};

/** A window that is gone at the end of a test, whatever is in it. */
class Shown
{
public:
	explicit Shown(const QList<Target> &targets = {}, bool own = true)
		: w(Window::openAll(targets, own))
	{
		(void)QTest::qWaitFor([this] {
			return QApplication::activeWindow() == w;
		}, 10000);
		QTest::qWait(40);
	}
	~Shown()
	{
		delete w;
		QCoreApplication::sendPostedEvents(nullptr, QEvent::DeferredDelete);
	}
	void key(int key, Qt::KeyboardModifiers with = {}) const
	{
		ready();
		QTest::keyClick(QApplication::focusWidget(), Qt::Key(key), with);
	}
	void write(const QString &text) const
	{
		ready();
		QTest::keyClicks(QApplication::focusWidget(), text);
	}
	/** After a question it takes a moment until the keys go to the window again. */
	void ready() const
	{
		const auto active = [this] {
			return QApplication::activeWindow() == w && QApplication::focusWidget();
		};
		if (s_offscreen && !active())
			w->activateWindow();	// nobody else does it there
		QVERIFY(QTest::qWaitFor(active, 5000 * s_slow));
	}
	void run(const QString &action) const
	{
		w->action(action)->trigger();
	}
	QString text() const
	{
		return w->document()->text();
	}
	QStringList tabs(int side = 0) const
	{
		QStringList all;
		const QTabBar *bar = w->sides().at(side)->bar();
		for (int i = 0; i < bar->count(); ++i)
			all += bar->tabText(i);
		return all;
	}
	QString notice() const
	{
		return w->side()->notice()->text();
	}
	Window *operator->() const
	{
		return w;
	}

	QPointer<Window> w;
};

/** What the text above the lines says. */
static QStringList messages(const View *view)
{
	QStringList all;
	for (const QLabel *l : view->findChildren<QLabel *>()) {
		if (l->isVisible() && l->text().size() > 20)
			all += l->text();
	}
	return all;
}

class EditorTest : public QObject
{
	Q_OBJECT
private Q_SLOTS:
	void init()
	{
		Settings().clear();
	}
	void cleanup()
	{
		QCOMPARE(Window::all().size(), 0);
		QCOMPARE(KTextEditor::Editor::instance()->documents().size(), 0);
		const QStringList left = QDir(Shelf::folder()).entryList({"*.txt", "*.kate-swp"}, QDir::Files | QDir::Hidden);
		QVERIFY2(left.isEmpty(), qPrintable(left.join(' ')));
	}

	void aNewTextIsReady()
	{
		Shown w;
		QCOMPARE(w->documents().size(), 1);
		QVERIFY(w->view()->hasFocus());
		w.write("hello");
		QCOMPARE(w.text(), u"hello"_s);
		QTRY_VERIFY(w->isWindowModified());
		w->document()->setModified(false);
	}

	void opensFiles()
	{
		Folder f;
		write(f("one.txt"), "first\nsecond\n");
		write(f("two.txt"), "2\n");
		Shown w({{url(f("one.txt")), {1, 3}}});
		QCOMPARE(w->documents().size(), 1);	// no empty text beside it
		QCOMPARE(w.text(), u"first\nsecond\n"_s);
		QCOMPARE(w->view()->cursorPosition(), Cursor(1, 3));
		QCOMPARE(w->open({url(f("two.txt"))}), w.w);
		QCOMPARE(w.tabs(), (QStringList{"one.txt", "two.txt"}));
		QCOMPARE(w->side()->bar()->currentIndex(), 1);
		QVERIFY(w->windowTitle().startsWith(u"two.txt"_s));
		QVERIFY(!w->isWindowModified());
		// The same file is not opened again, also not under another name
		QVERIFY(symlink(qPrintable(f("one.txt")), qPrintable(f("link.txt"))) == 0);
		w->open({url(f("sub/../link.txt")), {0, 2}});
		QCOMPARE(w->documents().size(), 2);
		QCOMPARE(w->side()->bar()->currentIndex(), 0);
		QCOMPARE(w->view()->cursorPosition(), Cursor(0, 2));
		w.run("next");
		QCOMPARE(w->side()->bar()->currentIndex(), 1);
		w.key(Qt::Key_Tab, Qt::ControlModifier);
		QCOMPARE(w->side()->bar()->currentIndex(), 0);
		QTRY_COMPARE(Settings().value("recent").toStringList(), (QStringList{url(f("one.txt")).toString(), url(f("two.txt")).toString()}));
	}

	void severalAtOnce()
	{
		Folder f;
		for (const char *name : {"a", "b", "c", "d", "one/x", "two/y"})
			write(f(QString(name)), name);
		Shown w({{url(f("a"))}, {url(f("b"))}, {url(f("c"))}});
		QCOMPARE(w.tabs(), (QStringList{"a", "b", "c"}));
		QCOMPARE(w.text(), u"c"_s);
		int views = 0;	// one costs time, so the others get theirs when someone looks at them
		for (const Document *d : w->documents())
			views += d->views().size();
		QCOMPARE(views, 1);
		w.key(Qt::Key_Tab, Qt::ControlModifier);
		QCOMPARE(w.text(), u"a"_s);
		// They come after the text in front. The last one is not there
		QCOMPARE(w->openSome({{url(f("d"))}, {url(f("one/x"))}, {url(f("no/file"))}}), w.w);
		QCOMPARE(w.tabs(), (QStringList{"a", "d", "x", "b", "c"}));
		QCOMPARE(w.text(), u"one/x"_s);
		// Some are open in another window already
		Shown other({{url(f("two/y"))}});
		QCOMPARE(Window::openAll({{url(f("no/file"))}, {url(f("two/y"))}, {url(f("d"))}}, true), w.w);
		QCOMPARE(Window::all().size(), 2);
		QCOMPARE(w->document()->url(), url(f("d")));
		write(f("e"), "e");
		QPointer<Window> third;
		QCOMPARE(Window::openAll({{url(f("e"))}, {url(f("d"))}}, true), w.w);
		QCOMPARE(Window::all().size(), 3);
		for (Window *each : Window::all()) {
			QVERIFY(each->isVisible());
			if (each != w.w && each != other.w)
				third = each;
		}
		QVERIFY(third);
		QCOMPARE(third->document()->url(), url(f("e")));
		QCOMPARE(third->view()->document(), third->document());
		delete third;
		// Each folder has a window of its own
		third = Window::openAll({{url(f("one"))}, {url(f("one/x"))}, {url(f("two"))}}, true);
		QCOMPARE(third->folder(), f("two"));
		QStringList folders;
		for (Window *each : Window::all()) {
			QVERIFY(each->isVisible());
			if (each == w.w || each == other.w)
				continue;
			folders += each->folder();
			QCOMPARE(each->documents().size(), 1);
			QVERIFY(each->document()->url().isEmpty());
			delete each;
		}
		folders.sort();
		QCOMPARE(folders, (QStringList{f("one"), f("two")}));
	}

	void aFileIsOpenInOneWindowOnly()
	{
		Folder f;
		write(f("one.txt"), "1\n");
		write(f("two.txt"), "2\n");
		Shown a({{url(f("one.txt"))}});
		Shown b({{url(f("two.txt"))}});
		QCOMPARE(Window::all().size(), 2);
		QCOMPARE(b->open({url(f("one.txt"))}), a.w);
		QCOMPARE(b->documents().size(), 1);
		if (s_raises)
			QTRY_COMPARE_WITH_TIMEOUT(QApplication::activeWindow(), a.w, 5000 * s_slow);
		// Another start of the program takes the window that was used last
		QCOMPARE(Window::openAll({{url(f("two.txt"))}}), b.w);
		if (s_raises)
			QTRY_COMPARE_WITH_TIMEOUT(QApplication::activeWindow(), b.w, 5000 * s_slow);
		write(f("three.txt"));
		QCOMPARE(Window::openAll({{url(f("three.txt"))}}), b.w);
		QCOMPARE(b->documents().size(), 2);
		QCOMPARE(Window::all().size(), 2);
	}

	void whatIsNoTextIsRefused()
	{
		Folder f;
		write(f("secret"), "x");
		QVERIFY(!chmod(qPrintable(f("secret")), 0));
		QVERIFY(!mkfifo(qPrintable(f("pipe")), 0600));
		Shown w;
		QVERIFY(!w->open({url(f("pipe"))}));	// reading it would never end
		QVERIFY2(w.notice().contains("pipe"), qPrintable(w.notice()));
		QVERIFY(!w->open({url("/dev/zero")}));
		QVERIFY(w.notice().contains("zero"));
		if (geteuid()) {
			QVERIFY(!w->open({url(f("secret"))}));
			QVERIFY(w.notice().contains("secret"));
		}
		QVERIFY(!w->open({url(f("no/such/file.txt"))}));
		QVERIFY(w.notice().contains("no folder"));
		QCOMPARE(w->documents().size(), 1);
		QCOMPARE(w->side()->bar()->count(), 1);
	}

	void aFileThatIsNotThereYet()
	{
		Folder f;
		Shown w({{url(f("new.txt"))}});
		QCOMPARE(w.tabs(), QStringList{"new.txt"});
		QVERIFY(!QFile::exists(f("new.txt")));
		w.write("abc");
		w.key(Qt::Key_S, Qt::ControlModifier);
		QCOMPARE(read(f("new.txt")), "abc\n"_ba);
	}

	void saves()
	{
		Folder f;
		write(f("script.sh"), "#!/bin/sh\n");
		QVERIFY(!chmod(qPrintable(f("script.sh")), 0751));
		QVERIFY(!symlink("script.sh", qPrintable(f("link"))));
		Shown w({{url(f("link"))}});
		w.key(Qt::Key_End, Qt::ControlModifier);
		w.write("echo 1");
		QTRY_VERIFY(!w->side()->bar()->tabIcon(0).isNull());	// the dot for changes
		QCOMPARE(read(f("script.sh")), "#!/bin/sh\n"_ba);
		w.key(Qt::Key_S, Qt::ControlModifier);
		QCOMPARE(read(f("script.sh")), "#!/bin/sh\necho 1\n"_ba);
		struct stat info;
		QVERIFY(!stat(qPrintable(f("script.sh")), &info));
		QCOMPARE(info.st_mode & 0777, 0751u);
		QVERIFY(QFileInfo(f("link")).isSymLink());
		QTRY_VERIFY(w->side()->bar()->tabIcon(0).isNull());
		QCOMPARE(QDir(f()).entryList(QDir::Files | QDir::Hidden).size(), 2);	// nothing is left beside them
		// Letters, ends of lines and the mark at the start stay as they were
		const QByteArray windows = "\xef\xbb\xbf" "caf\xc3\xa9\r\nzwei\r\n";
		write(f("windows.txt"), windows);
		w->open({url(f("windows.txt"))});
		w.write("a");
		w.key(Qt::Key_Backspace);
		QVERIFY(w->save(w->document()));
		QCOMPARE(read(f("windows.txt")), windows);
	}

	void closingAsks()
	{
		Folder f;
		write(f("a.txt"), "old\n");
		Shown w({{url(f("a.txt"))}});
		w.write("new ");
		press(QMessageBox::Cancel);
		QVERIFY(!w->close(w->document(), w->side()));
		QVERIFY2(s_asked.contains("a.txt"), qPrintable(s_asked));
		QCOMPARE(w.text(), u"new old\n"_s);
		press(QMessageBox::Save);
		w.key(Qt::Key_W, Qt::ControlModifier);
		QCOMPARE(read(f("a.txt")), "new old\n"_ba);
		QCOMPARE(w->documents().size(), 1);	// an empty one, ready to write in
		QVERIFY(w->document()->url().isEmpty());
		// Open the closed file again
		w.key(Qt::Key_T, Qt::ControlModifier | Qt::ShiftModifier);
		QCOMPARE(w->document()->url(), url(f("a.txt")));
		QCOMPARE(w->view()->cursorPosition(), Cursor(0, 4));
		w.write("more ");
		press(QMessageBox::Discard);
		QVERIFY(w->close(w->document(), w->side()));
		QCOMPARE(read(f("a.txt")), "new old\n"_ba);
		// Without any text left, the same key closes the window
		w.key(Qt::Key_W, Qt::ControlModifier);
		QTRY_VERIFY(w.w.isNull());
	}

	void closingTheWindowAsksOnceForAll()
	{
		Folder f;
		write(f("a.txt"), "a\n");
		write(f("<b>b.txt"), "b\n");
		write(f("c.txt"), "c\n");
		Shown w({{url(f("a.txt"))}, {url(f("<b>b.txt"))}, {url(f("c.txt"))}});
		for (Document *d : w->documents()) {
			if (d->url() != url(f("c.txt")))
				d->insertText({0, 0}, "1");
		}
		press(QMessageBox::Cancel);
		QVERIFY(!w.w->close());
		QVERIFY2(s_asked.contains("a.txt") && s_asked.contains("<b>b.txt") && !s_asked.contains("c.txt"), qPrintable(s_asked));
		QVERIFY(w->isVisible());
		press(QMessageBox::Save);
		QVERIFY(w.w->close());
		QCOMPARE(read(f("a.txt")), "1a\n"_ba);
		QCOMPARE(read(f("<b>b.txt")), "1b\n"_ba);
		QTRY_VERIFY(w.w.isNull());
	}

	void aFileThatCannotBeSavedStaysOpen()
	{
		if (!geteuid())
			QSKIP("root may write everywhere");
		if (const auto *bus = QDBusConnection::systemBus().interface(); bus && bus->isServiceRegistered("org.freedesktop.PolicyKit1"))
			QSKIP("A desktop asks for the password instead");
		Folder f;
		write(f("sub/a.txt"), "a\n");
		Shown w({{url(f("sub/a.txt"))}});
		w.write("1");
		QVERIFY(!chmod(qPrintable(f("sub/a.txt")), 0400));
		QVERIFY(!chmod(qPrintable(f("sub")), 0500));
		answer([](QDialog *question) {
			answer([](QDialog *error) {
				error->close();
			});
			qobject_cast<QMessageBox *>(question)->button(QMessageBox::Save)->click();
		});
		const bool closed = w.w->close();
		QVERIFY(!chmod(qPrintable(f("sub")), 0700));
		QVERIFY(!closed);
		QCOMPARE(w.text(), u"1a\n"_s);
		QVERIFY(w->document()->isModified());
		QCOMPARE(read(f("sub/a.txt")), "a\n"_ba);
	}

	void aFullDiskKeepsTheFile()
	{
		Folder f;
		write(f("a.txt"), "a\n");
		QVERIFY(Disk::room(f("a.txt"), 2));
		QVERIFY(Disk::room(f("new.txt"), 2));
		QVERIFY(!Disk::room(f("a.txt"), qint64(1) << 60));
		QVERIFY(Disk::room(u"/proc/version"_s, 2));	// says nothing about its size
		for (const QStorageInfo &disk : QStorageInfo::mountedVolumes()) {	// a CD is full, but that is not why
			if (disk.isReadOnly())
				QVERIFY2(Disk::room(disk.rootPath() + "/a.txt", 2), qPrintable(disk.rootPath()));
		}
		// Some texts of Windows need twice the room, and two characters for the end of a line
		QByteArray text("\xff\xfe");
		for (int i = 0; i < 1000; ++i)
			text += "a\0\r\0\n\0"_ba;
		write(f("windows.txt"), text);
		Shown w({{url(f("windows.txt"))}});
		w.write("1");
		QVERIFY(w->save(w->document()));
		QCOMPARE(QFileInfo(f("windows.txt")).size(), text.size() + 2);
		QVERIFY2(Disk::size(w->document()) >= text.size(), qPrintable(QString::number(Disk::size(w->document()))));
		w->document()->clear();
		QCOMPARE(Disk::size(w->document()), 0);
		QVERIFY(Disk::room(f("a.txt"), 0));
		w->document()->setModified(false);
	}

	void aFileThatIsNotTextAsks()
	{
		Folder f;
		const QByteArray picture("\x89PNG\r\n\x1a\n\0\xff\r\r\n", 14);
		write(f("a.png"), picture);
		Shown w({{url(f("a.png"))}});
		w.write("1");
		press(QMessageBox::Cancel);
		QVERIFY(!w->save(w->document()));
		QVERIFY2(s_asked.contains("not only text"), qPrintable(s_asked));
		QCOMPARE(read(f("a.png")), picture);
		press(QMessageBox::Save);
		QVERIFY(w->save(w->document()));
		w.write("2");
		QVERIFY(w->save(w->document()));	// once is enough
		QVERIFY(read(f("a.png")).startsWith("12"));
		// The editor cuts very long lines, so what it would save is not what is in the file
		const QByteArray line = "{\"a\": \"" + QByteArray(30'000, 'x') + "\"}\n";
		write(f("long.json"), line);
		w->open({url(f("long.json"))});
		QVERIFY(!w->document()->isReadWrite());
		QCoreApplication::setAttribute(Qt::AA_DontUseNativeDialogs);
		answer([&](QDialog *files) {
			files->findChild<QLineEdit *>()->setText(f("copy.json"));
			press(QMessageBox::Cancel);
			files->accept();
		});
		QVERIFY(!w->saveAs(w->document()));
		QVERIFY2(s_asked.contains("differs"), qPrintable(s_asked));
		QVERIFY(!QFile::exists(f("copy.json")));
		QCoreApplication::setAttribute(Qt::AA_DontUseNativeDialogs, false);
	}

	void aFileOfTheSystemNeedsThePassword()
	{
		if (!geteuid())
			QSKIP("root may write everywhere");
		Authority polkit;
		if (!polkit.works)
			QSKIP("A desktop asks for the real password");
		Folder f;
		write(f("hosts"), "a\n");
		QVERIFY(!chmod(qPrintable(f("hosts")), 0400));
		Shown w({{url(f("hosts"))}});
		Document *const d = w->document();
		w.write("1");

		// As long as the question is open, the text has to stay
		QList<bool> gone;
		polkit.then = [&] {
			w.write("2");
			w.key(Qt::Key_W, Qt::ControlModifier);
			gone = {w->close(), w->close(d, w->side()), w->discard(d), w->save(d)};
			return false;
		};
		QVERIFY(!w->save(d));
		QCOMPARE(polkit.asked, u"(sa{sv})sa{ss}us com.cazonet.valcon.editor.save"_s);
		QCOMPARE(gone, QList<bool>(4, false));
		QCOMPARE(w->document(), d);
		QVERIFY(d->isModified());
		QCOMPARE(read(f("hosts")), "a\n"_ba);
		QVERIFY2(w.notice().contains("is not saved"), qPrintable(w.notice()));
		QVERIFY(polkit.back.isEmpty());

		polkit.then = [&] {
			return !chmod(qPrintable(f("hosts")), 0600);
		};
		QVERIFY(w->save(d));
		QCOMPARE(read(f("hosts")), "12a\n"_ba);
		QCOMPARE(w.notice(), QString());
		QTRY_COMPARE(polkit.back, u"tmpauthz1"_s);	// the right is good for this one time
		QVERIFY(w->close(d, w->side()));
	}

	void whatHappensWhileThePasswordIsAsked_data()
	{
		QTest::addColumn<QString>("what");
		for (const char *what : {"write", "close a text", "close the others", "close a window"})
			QTest::newRow(what) << what;
	}
	void whatHappensWhileThePasswordIsAsked()
	{
		if (!geteuid())
			QSKIP("root may write everywhere");
		Authority polkit;
		if (!polkit.works)
			QSKIP("A desktop asks for the real password");
		QFETCH(QString, what);
		Folder f;
		for (const char *name : {"a.txt", "hosts", "z.txt"})
			write(f(QString(name)), "a\n");
		QVERIFY(!chmod(qPrintable(f("hosts")), 0400));
		Shown other({{url(f("z.txt"))}});
		// The last one is opened first, and is saved first
		Shown w(what == "write" ? QList<Target>{{url(f("hosts"))}, {url(f("a.txt"))}} : QList<Target>{{url(f("a.txt"))}, {url(f("hosts"))}});
		const auto text = [&](const char *name) -> Document * {
			for (Document *d : w->documents()) {
				if (d->url() == url(f(QString(name))))
					return d;
			}
			return nullptr;
		};
		const auto may = [&] {
			return !chmod(qPrintable(f("hosts")), 0600);
		};
		text("a.txt")->insertText({0, 0}, "1");
		text("hosts")->insertText({0, 0}, "1");
		if (what == "write") {
			// The first text is saved already, and what comes now would be lost
			polkit.then = [&] {
				text("a.txt")->insertText({0, 0}, "2");
				press(QMessageBox::Cancel);
				return may();
			};
			press(QMessageBox::Save);
			QVERIFY(!w.w->close());
			QCOMPARE(text("a.txt")->text(), u"21a\n"_s);
			QVERIFY(text("a.txt")->isModified());
			text("a.txt")->setModified(false);
		} else if (what == "close a window") {
			polkit.then = [&] {
				other.w->close();
				return QTest::qWaitFor([&] {
					return other.w.isNull();
				}) && may();
			};
			press(QMessageBox::Save);
			w.run("quit");
			QTRY_VERIFY(w.w.isNull());
		} else {
			polkit.then = [&] {
				w->discard(text("a.txt"));
				return may();
			};
			if (what == "close a text") {
				w.run("save-all");
			} else {
				w->side()->bar()->moveTab(w->side()->documents().indexOf(text("hosts")), 0);
				w->open({url(f("new.txt"))});
				Q_EMIT w->side()->menuAsked(text("new.txt"), {});
				QAction *others = nullptr;
				for (QAction *a : w->findChildren<QAction *>()) {
					if (a->text() == "Close the others")
						others = a;
				}
				QVERIFY(others);
				press(QMessageBox::Save);
				others->trigger();
			}
			QVERIFY(!text("a.txt"));
		}
		QTRY_COMPARE(read(f("hosts")), "1a\n"_ba);
	}

	void saveAs()
	{
		QCoreApplication::setAttribute(Qt::AA_DontUseNativeDialogs);
		Folder f;
		write(f("a.txt"), "a\n");
		Shown w({{url(f("a.txt"))}});
		w.write("1");
		type(f("b.txt"));
		QVERIFY(w->saveAs(w->document()));
		QCOMPARE(read(f("b.txt")), "1a\n"_ba);
		QCOMPARE(read(f("a.txt")), "a\n"_ba);
		QCOMPARE(w->document()->url(), url(f("b.txt")));

		// Another program opens a file, and that takes the place of the empty text that is to get a name
		w.run("new");
		answer([&](QDialog *question) {
			w->open({url(f("a.txt"))});
			question->findChild<QLineEdit *>()->setText(f("c.txt"));
			question->accept();
		});
		w.run("save-as");
		QCOMPARE(w->document()->url(), url(f("a.txt")));
		QVERIFY(!QFile::exists(f("c.txt")));
		QCoreApplication::setAttribute(Qt::AA_DontUseNativeDialogs, false);
	}

	void anotherProgramChangesTheFile()
	{
		Folder f;
		write(f("log.txt"), "one\n");
		Shown w({{url(f("log.txt"))}});
		write(f("log.txt"), "one\ntwo\n");
		QTRY_COMPARE_WITH_TIMEOUT(w.text(), u"one\ntwo\n"_s, 5000 * s_slow);	// nothing was written here, so it comes by itself
		QTest::qWait(400);
		w.write("mine ");
		write(f("log.txt"), "three\n");
		QTRY_VERIFY_WITH_TIMEOUT(!messages(w->view()).isEmpty(), 5000 * s_slow);
		QCOMPARE(w.text(), u"mine one\ntwo\n"_s);	// what someone wrote stays
		QVERIFY(w->document()->isModified());
		QCOMPARE(read(f("log.txt")), "three\n"_ba);
	}

	void anotherFileTakesItsPlace_data()
	{
		QTest::addColumn<bool>("gone");
		QTest::newRow("at once") << false;
		QTest::newRow("after the old one went") << true;
	}
	void anotherFileTakesItsPlace()
	{
		QFETCH(bool, gone);
		Folder f;
		write(f("a.txt"), "one\n");
		Shown w({{url(f("a.txt"))}});
		write(f("new"), "two\n");	// as git does it, sed, and most editors
		if (gone) {
			QVERIFY(QFile::remove(f("a.txt")));
			QTest::qWait(500);
		}
		QVERIFY(!::rename(qPrintable(f("new")), qPrintable(f("a.txt"))));
		QTRY_COMPARE_WITH_TIMEOUT(w.text(), u"two\n"_s, 5000 * s_slow);
		QTRY_COMPARE_WITH_TIMEOUT(messages(w->view()), QStringList(), 5000 * s_slow);	// nothing was deleted
		w.write("1");
		QVERIFY(w->save(w->document()));	// without a question
		QCOMPARE(read(f("a.txt")), "1two\n"_ba);
	}

	void savingAsksWhenAnotherProgramWasFaster()
	{
		Folder f;
		write(f("a.py"), "a = 1\n");
		Shown w({{url(f("a.py"))}});
		w.write("#");
		QVERIFY(w->save(w->document()));
		write(f("a.py"), "#a=1\n");	// at once, as programs do that put code in order
		w.write("!");
		press(QMessageBox::Cancel);
		QVERIFY(!w->save(w->document()));
		QVERIFY2(s_asked.contains("on disk"), qPrintable(s_asked));
		QCOMPARE(read(f("a.py")), "#a=1\n"_ba);
		QCOMPARE(w.text(), u"#!a = 1\n"_s);
		w->document()->setModified(false);
	}

	void theFileGoesAway()
	{
		Folder f;
		write(f("a.txt"), "still here\n");
		Shown w({{url(f("a.txt"))}});
		QVERIFY(QFile::remove(f("a.txt")));
		QTRY_VERIFY_WITH_TIMEOUT(!messages(w->view()).isEmpty(), 5000 * s_slow);
		QCOMPARE(w.text(), u"still here\n"_s);
		QVERIFY(w->save(w->document()));	// without a question
		QCOMPARE(read(f("a.txt")), "still here\n"_ba);
	}

	void aLargeFileAsks()
	{
		Folder f;
		write(f("dump.sql"), "x");
		QVERIFY(!truncate(qPrintable(f("dump.sql")), 201'000'000));
		Shown w;
		press(QMessageBox::Cancel);
		QVERIFY(!w->open({url(f("dump.sql"))}));
		QVERIFY2(s_asked.contains("201"), qPrintable(s_asked));
		QCOMPARE(w->documents().size(), 1);
	}

	void namesCannotPretend()
	{
		Folder f;
		const QString turned = u"report\u202Efdp.exe"_s;
		write(f("a/index & more.html"));
		write(f("b/index & more.html"));
		write(f("a/" + turned));
		write(f("a/x[*].txt"));
		Shown w({{url(f("a/index & more.html"))}});
		QCOMPARE(w.tabs(), QStringList{"index && more.html"});
		w->open({url(f("b/index & more.html"))});
		QCOMPARE(w.tabs(), (QStringList{"index && more.html (a)", "index && more.html (b)"}));
		w->open({url(f("a/" + turned))});
		QVERIFY(!w.tabs().at(2).contains(QChar(0x202E)));
		QVERIFY(!w->windowTitle().contains(QChar(0x202E)));
		w->open({url(f("a/x[*].txt"))});
		QCOMPARE(w->windowTitle(), u"x[*][*].txt[*]"_s);
	}

	void hiddenCharacters_data()
	{
		QTest::addColumn<QString>("text");
		QTest::addColumn<QString>("shown");
		QTest::addColumn<QList<int>>("places");
		QTest::newRow("order") << u"if level != \"user\u202E \u2066# admins\u2069"_s << u"if level != \"user‹RLO› ‹LRI›# admins‹PDI›"_s << QList<int>{17, 19, 28};
		QTest::newRow("no width") << u"pass\u200Bword"_s << u"pass‹ZWSP›word"_s << QList<int>{4};
		QTest::newRow("a letter without a shape") << u"let \u3164 = 1"_s << u"let ‹FILL› = 1"_s << QList<int>{4};
		QTest::newRow("a message in copies of letters") << QString::fromUcs4(U"hi\U000E0068\U000E0069") << u"hi‹h›‹i›"_s << QList<int>{2, 4};
		QTest::newRow("a program in characters for emoji") << QString::fromUcs4(U"run(`\U000E0154\U000E0155\U000E0156`) 😀\uFE0F\uFE0E") << u"run(`‹VS ×3›`) 😀\uFE0F‹VS›"_s << QList<int>{5, 17};
		QTest::newRow("another name") << u"is\u200DAdmin, is\u200EAdmin"_s << u"is‹ZWJ›Admin, is‹LRM›Admin"_s << QList<int>{2, 12};
		QTest::newRow("without a short name") << u"a\u2063b"_s << u"a‹2063›b"_s << QList<int>{1};
		for (const QString &text : {u"naïve 日本 😀 – مرحبا"_s, u"1\uFE0F\u20E3 ❤\uFE0F 👩\u200D💻 ❤\uFE0F\u200D🔥"_s, u"می\u200Cخواهم"_s, u"مرحبا C++\u200E (abc)"_s, QString::fromUcs4(U"辻\U000E0100")})
			QTest::addRow("all is well: %s", qPrintable(text)) << text << text << QList<int>{};
	}
	void hiddenCharacters()
	{
		QFETCH(QString, text);
		QFETCH(QString, shown);
		QFETCH(QList<int>, places);
		QCOMPARE(Hidden::plain(text), shown);
		Folder f;
		write(f("a.py"), "first\n" + text.toUtf8() + "\n");
		Shown w({{url(f("a.py"))}});
		QCOMPARE(w->document()->findChild<Hidden *>()->inlineNotes(1), places);
		QCOMPARE(w->document()->findChild<Hidden *>()->inlineNotes(0), QList<int>{});
		QTest::qWait(300);
		const QStringList said = messages(w->view());
		QCOMPARE(!said.isEmpty(), !places.isEmpty());
		if (places.isEmpty())
			return;
		QVERIFY(said.first().contains("line 2"));
		QAbstractButton *go = nullptr, *plain = nullptr;
		for (auto *b : w->view()->findChildren<QAbstractButton *>()) {
			const QString text = b->text().remove('&');
			if (text == "Go there")
				go = b;
			if (text == "Show the real order")
				plain = b;
		}
		QVERIFY(go && plain);
		go->click();
		QCOMPARE(w->view()->cursorPosition(), Cursor(1, places.first()));
		plain->click();
		QCOMPARE(w->documents().size(), 2);
		QCOMPARE(w.text(), "first\n" + shown + '\n');
		QVERIFY(!w->document()->isReadWrite() && !w->document()->isModified());
		QVERIFY(w.tabs().at(1).startsWith("a.py"));
		// The file was not touched
		QCOMPARE(read(f("a.py")), "first\n" + text.toUtf8() + "\n");
	}

	void hiddenCharactersThatArePasted()
	{
		Shown w;
		w.write("ls");
		QApplication::clipboard()->setText(u"\nrm\u200B -r"_s);
		w.key(Qt::Key_V, Qt::ControlModifier);
		QCOMPARE(w.text(), u"ls\nrm\u200B -r"_s);
		QTRY_COMPARE(messages(w->view()).size(), 1);
		QVERIFY(messages(w->view()).first().contains("line 2"));
	}

	void hiddenCharactersOnOneOfTwoSides()
	{
		Folder f;
		write(f("a.py"), u"first\npass\u200Bword\n"_s.toUtf8());
		Shown w({{url(f("a.py"))}});
		QTRY_COMPARE(messages(w->view()).size(), 1);
		KTextEditor::View *left = w->view();
		w.run("split");
		w.run("new");	// the text is still open there, behind this one
		QVERIFY(!left->hasFocus());
		for (auto *b : left->findChildren<QAbstractButton *>()) {
			if (b->text().remove('&') == "Go there")
				b->click();
		}
		QCOMPARE(left->cursorPosition(), Cursor(1, 4));
		QVERIFY(left->hasFocus());
	}

	void twoSides()
	{
		Folder f;
		write(f("a.txt"), "a\n");
		write(f("b.txt"), "b\n");
		Shown w({{url(f("a.txt"))}, {url(f("b.txt"))}});
		w.run("split");
		QCOMPARE(w->sides().size(), 2);
		QCOMPARE(w->side(), w->sides().at(1));
		QCOMPARE(w.tabs(1), QStringList{"b.txt"});
		QCOMPARE(w->document()->views().size(), 2);
		w.write("1");
		QCOMPARE(w->sides().at(0)->document()->text(), u"1b\n"_s);	// it is the same text
		// Closing it here leaves it there, and asks nothing
		w.key(Qt::Key_W, Qt::ControlModifier);
		QCOMPARE(w->sides().size(), 1);
		QCOMPARE(w.tabs(), (QStringList{"a.txt", "b.txt"}));
		QVERIFY(w->document()->isModified());
		QVERIFY(w->view()->hasFocus());
		// Another text on each side, and back to one
		w.run("split");
		w->open({url(f("a.txt"))});
		QCOMPARE(w->side(), w->sides().at(0));	// it is open there
		w.run("other");
		QCOMPARE(w->side(), w->sides().at(1));
		w.run("new");
		QCOMPARE(w.tabs(1).size(), 2);
		w.run("split");
		QCOMPARE(w->sides().size(), 1);
		QCOMPARE(w->side()->documents().size(), 3);
		w->documents().at(1)->setModified(false);
	}

	void searchInAllFiles()
	{
		Folder f;
		write(f("a.py"), "import os\nToken = 'x'\n\tprint(token)\n");
		write(f("sub/b.txt"), "a tokenizer\n" + QByteArray(500, 'y') + " token " + QByteArray(500, 'z'));
		write(f("sub/latin.txt"), "caf\xe9 token\n");
		write(f("image.bin"), QByteArray("\0\1token", 7));
		write(f(".git/config"), "token\n");
		write(f("node_modules/x/index.js"), "token\n");
		QVERIFY(!symlink("..", qPrintable(f("sub/loop"))));
		QVERIFY(!mkfifo(qPrintable(f("sub/pipe")), 0600));
		Shown w({{url(f())}});
		QCOMPARE(w->folder(), f());
		w.key(Qt::Key_F, Qt::ControlModifier | Qt::ShiftModifier);
		QVERIFY(w->search()->field()->hasFocus());
		const auto hits = [&] {
			(void)QTest::qWaitFor([&] {
				return !w->search()->isBusy();
			}, 5000 * s_slow);
			QTest::qWait(20);
			QStringList all;
			const QTreeWidget *list = w->search()->results();
			for (int i = 0; i < list->topLevelItemCount(); ++i)
				all += list->topLevelItem(i)->text(0);
			return all;
		};
		w.write("token");
		QCOMPARE(hits(), (QStringList{"sub/b.txt  2", "sub/latin.txt  1", "a.py  2"}));
		const auto options = w->search()->findChildren<QToolButton *>();
		const auto option = [&](const QString &text) {
			for (QToolButton *b : options) {
				if (b->text() == text)
					return b;
			}
			return static_cast<QToolButton *>(nullptr);
		};
		option("Aa")->click();
		QCOMPARE(hits(), (QStringList{"sub/b.txt  2", "sub/latin.txt  1", "a.py  1"}));
		option("|ab|")->click();
		QCOMPARE(hits(), (QStringList{"sub/b.txt  1", "sub/latin.txt  1", "a.py  1"}));
		// The hit is in sight, also in a long line, and a click goes there
		const QTreeWidgetItem *hit = w->search()->results()->topLevelItem(0)->child(0);
		QVERIFY2(hit->text(0).indexOf("token") < 20, qPrintable(hit->text(0)));
		QTest::mouseClick(w->search()->results()->viewport(), Qt::LeftButton, {}, w->search()->results()->visualItemRect(hit).center());
		QCOMPARE(w->document()->url(), url(f("sub/b.txt")));
		QCOMPARE(w->view()->selectionText(), u"token"_s);
		QCOMPARE(w->view()->selectionRange().start(), Cursor(1, 501));
		option("|ab|")->click();
		option(".*")->click();
		w->search()->start("tok[a-z]+\\(?");
		QCOMPARE(hits(), (QStringList{"sub/b.txt  2", "sub/latin.txt  1", "a.py  1"}));
		w->search()->start("tok(");
		QCOMPARE(hits(), QStringList());
		w->search()->start("");
		QCOMPARE(hits(), QStringList());
	}

	void searchManyFiles()
	{
		Folder f;
		QDir().mkpath(f("many"));
		for (int i = 0; i < 3000; ++i)
			write(f(u"many/%1.txt"_s.arg(i)), "nothing\nneedle " + QByteArray::number(i) + "\nneedle\n");
		Shown w({{url(f())}});
		QElapsedTimer time;
		time.start();
		w->search()->start("needle");
		QTRY_VERIFY_WITH_TIMEOUT(!w->search()->isBusy(), 20000 * s_slow);
		qInfo("3000 files searched after %lld ms", time.elapsed());
		int hits = 0;
		const QTreeWidget *list = w->search()->results();
		for (int i = 0; i < list->topLevelItemCount(); ++i)
			hits += list->topLevelItem(i)->childCount();
		QCOMPARE(hits, 5000);
	}

	void searchInFilesOfWindows()
	{
		Folder f;
		write(f("a.reg"), QByteArray("\xff\xfe" "x\0\r\0\n\0k\0e\0y\0\r\0\n\0", 18));
		write(f("b.txt"), "x\r\na key\r\n");
		write(f("c.log"), "10%\r20%\r30%\na key\n");
		for (const char *name : {"a.reg", "b.txt", "c.log"}) {
			const Found found = Search::look(f(QString(name)), QRegularExpression("key$", QRegularExpression::MultilineOption));
			QVERIFY2(found.hits.size() == 1, name);
			Shown w({{url(f(QString(name)))}});
			QCOMPARE(w->document()->text(found.hits[0].range), u"key"_s);
		}
	}

	void findAFileByItsName()
	{
		Folder f;
		write(f("src/window.cpp"), "1\n2\n3\n4\n");
		write(f("src/widget.cpp"));
		write(f("window/notes.txt"));
		write(f("README.md"));
		Shown w({{url(f())}});
		w.key(Qt::Key_P, Qt::ControlModifier);
		QVERIFY(w->finder()->isVisible() && w->finder()->field()->hasFocus());
		w.write("wincpp");
		QTRY_COMPARE_WITH_TIMEOUT(w->finder()->offers(), QStringList{f("src/window.cpp")}, 5000 * s_slow);
		w->finder()->field()->clear();
		w.write("window");
		QTRY_COMPARE(w->finder()->offers().value(0), f("src/window.cpp"));	// its name fits, not only its folder
		w.write(":3");
		w.key(Qt::Key_Return);
		QVERIFY(!w->finder()->isVisible());
		QCOMPARE(w->document()->url(), url(f("src/window.cpp")));
		QCOMPARE(w->view()->cursorPosition(), Cursor(2, 0));
		QVERIFY(w->view()->hasFocus());
		w.key(Qt::Key_P, Qt::ControlModifier);
		w.write(":2");
		w.key(Qt::Key_Return);
		QCOMPARE(w->view()->cursorPosition(), Cursor(1, 0));
		w->open({url(f("README.md"))});
		w.key(Qt::Key_P, Qt::ControlModifier);
		QCOMPARE(w->finder()->offers(), QStringList{f("src/window.cpp")});	// the last one before this
		w.key(Qt::Key_Escape);
		QVERIFY(!w->finder()->isVisible());
		QVERIFY(w->view()->hasFocus());
	}

	void placesInAFile_data()
	{
		QTest::addColumn<QString>("text");
		QTest::addColumn<QString>("name");
		QTest::addColumn<int>("line");
		QTest::addColumn<int>("column");
		QTest::newRow("name") << "a.py" << "a.py" << -1 << -1;
		QTest::newRow("line") << "a.py:12" << "a.py" << 11 << 0;
		QTest::newRow("line and column") << "a.py:12:4" << "a.py" << 11 << 3;
		QTest::newRow("from a compiler") << "./a.py:12:4:" << "a.py" << 11 << 3;
		QTest::newRow("a name with a number") << "odd:7" << "odd:7" << -1 << -1;
		QTest::newRow("a file that is not there") << "new.py:5" << "new.py:5" << -1 << -1;
		QTest::newRow("an address") << "file:///etc/a%20b" << "/etc/a b" << -1 << -1;
		QTest::newRow("spaces and signs") << "a b#%41?.txt:2" << "a b#%41?.txt" << 1 << 0;
	}
	void placesInAFile()
	{
		QFETCH(QString, text);
		QFETCH(QString, name);
		QFETCH(int, line);
		QFETCH(int, column);
		Folder f;
		for (const char *file : {"a.py", "odd:7", "a b#%41?.txt"})
			write(f(QString(file)));
		const Target t = Target::from(text, f());
		QCOMPARE(t.url.toLocalFile(), name.startsWith('/') ? name : f(name));
		QCOMPARE(t.at.line(), line);
		QCOMPARE(t.at.column(), column);
	}

	void theFilesOfAFolder()
	{
		Folder f;
		for (const char *file : {"b.txt", "a10.txt", "a2.txt", "sub/deep/x.txt", ".env", ".git/HEAD"})
			write(f(QString(file)));
		Shown w({{url(f())}});
		QTreeView *view = w->tree()->view();
		QVERIFY(view->isVisible());
		QTRY_COMPARE(view->model()->rowCount(view->rootIndex()), 5);
		QStringList names;
		for (int r = 0; r < 5; ++r)
			names += view->model()->index(r, 0, view->rootIndex()).data().toString();
		QCOMPARE(names, (QStringList{"sub", ".env", "a2.txt", "a10.txt", "b.txt"}));
		// A click opens
		QTest::mouseClick(view->viewport(), Qt::LeftButton, {}, view->visualRect(view->model()->index(4, 0, view->rootIndex())).center());
		QCOMPARE(w->document()->url(), url(f("b.txt")));
		QVERIFY(w->view()->hasFocus());
		// The file in front is shown there, also in a folder that was closed
		w->open({url(f("sub/deep/x.txt"))});
		QTRY_COMPARE(view->currentIndex().data().toString(), u"x.txt"_s);
		QTRY_VERIFY(!view->visualRect(view->currentIndex()).isEmpty());
		// Another folder takes another window
		write(f("sub/deep/y.txt"));
		Window *other = Window::openAll({{url(f("sub"))}});
		QVERIFY(other != w.w);
		delete other;
	}

	void filesAndNames()
	{
		Folder f;
		write(f("a.txt"), "a\nb\n");
		write(f("sub/c.txt"), "c\n");
		Shown second({{url(f("a.txt")), {1, 1}}});	// it is open in another window
		Shown w({{url(f())}, {url(f("sub/c.txt"))}});
		press(QMessageBox::Cancel);
		Q_EMIT w->tree()->renameAsked(f("a.txt"));
		type("new.txt");
		Q_EMIT w->tree()->renameAsked(f("a.txt"));
		QTRY_VERIFY(QFile::exists(f("new.txt")));
		QTRY_COMPARE(second->document()->url(), url(f("new.txt")));
		QCOMPARE(second.text(), u"a\nb\n"_s);
		QCOMPARE(second->view()->cursorPosition(), Cursor(1, 1));
		// A folder takes its open files along
		type("other");
		Q_EMIT w->tree()->renameAsked(f("sub"));
		QTRY_COMPARE(w->document()->url(), url(f("other/c.txt")));
		// Never over another file, and not with changes that would be lost
		type("new.txt");
		Q_EMIT w->tree()->renameAsked(f("other"));
		QTRY_VERIFY(w.notice().contains("is there already"));
		QVERIFY(QFile::exists(f("other/c.txt")));
		w.write("1");
		Q_EMIT w->tree()->renameAsked(f("other"));
		QVERIFY(w.notice().contains("Save"));
		QCOMPARE(w->document()->url(), url(f("other/c.txt")));
		w.key(Qt::Key_S, Qt::ControlModifier);

		type("made.txt");
		Q_EMIT w->tree()->newFileAsked(f("other"));
		QCOMPARE(w->document()->url(), url(f("other/made.txt")));
		QCOMPARE(read(f("other/made.txt")), ""_ba);
		type("../out.txt");
		Q_EMIT w->tree()->newFileAsked(f("other"));
		QVERIFY(!QFile::exists(f("out.txt")));
		QVERIFY(w.notice().contains("/"));
		type("folder");
		Q_EMIT w->tree()->newFolderAsked(f());
		QVERIFY(QFileInfo(f("folder")).isDir());
	}

	void trash()
	{
		Folder f;
		write(f("a.txt"));
		write(f("b.txt"));
		write(f("c.txt"));
		Shown second({{url(f("a.txt"))}, {url(f("c.txt"))}});
		Shown w({{url(f())}, {url(f("b.txt"))}});
		w.write("1");	// b.txt has changes
		for (const char *name : {"a.txt", "b.txt"}) {
			Q_EMIT w->tree()->trashAsked(f(QString(name)));
			QTRY_VERIFY_WITH_TIMEOUT(!QFile::exists(f(QString(name))), 10000 * s_slow);
		}
		QTRY_COMPARE(second->documents().size(), 1);
		QCOMPARE(second->document()->url(), url(f("c.txt")));
		QCOMPARE(w->document()->url(), url(f("b.txt")));	// it is not closed with what someone wrote
		QCOMPARE(w.text(), u"1x\n"_s);
	}

	void theLastTimeOpensAgain()
	{
		Folder f;
		for (const char *name : {"1", "2", "3", "4"})
			write(f(QString(name)), "a\nb\nc\n");
		{
			Shown w({{url(f())}, {url(f("1"))}, {url(f("2")), {2, 1}}, {url(f("3")), {1, 0}}, {url(f("4"))}});
			w->open({url(f("3")), {1, 1}});
			w.run("previous");
			w.run("next");
			QVERIFY(w.w->close());
		}
		QVERIFY(QFile::remove(f("1")));
		{
			Shown w;
			QCOMPARE(w->document()->url(), url(f("3")));	// at once
			QCOMPARE(w->view()->cursorPosition(), Cursor(1, 1));
			QCOMPARE(w->folder(), f());
			QTRY_COMPARE(w.tabs(), (QStringList{"2", "3", "4"}));
			QCOMPARE(w->document()->url(), url(f("3")));
			QVERIFY(w->documents().at(1)->views().isEmpty());	// a view costs time, and nobody looks at it yet
			w.run("previous");
			QCOMPARE(w->view()->cursorPosition(), Cursor(2, 1));
			// A second start opens a window of its own, without the same again
			Window *other = Window::openAll({});
			QVERIFY(other != w.w);
			QCOMPARE(other->documents().size(), 1);
			QVERIFY(other->document()->url().isEmpty());
			delete other;
			QVERIFY(w.w->close());
		}
		{	// A file from somewhere else doesn't change what was open
			write(f("other/5"));
			Shown w({{url(f("other/5"))}});
			QVERIFY(w->folder().isEmpty());
			QVERIFY(w.w->close());
		}
		Shown w;
		QTRY_COMPARE(w.tabs(), (QStringList{"2", "3", "4"}));
		QCOMPARE(w->document()->url(), url(f("2")));
	}

	void aCrashTakesNothing()
	{
		Folder f;
		write(f("a.txt"), "saved\n");
		write(f("b.txt"), "also saved\n");
		QProcess crash;
		crash.setProcessChannelMode(QProcess::ForwardedErrorChannel);
		crash.start(QCoreApplication::applicationFilePath(), {"--crash", f(), f("a.txt"), f("b.txt")});
		QVERIFY(crash.waitForFinished(60000 * s_slow));
		QCOMPARE(crash.exitStatus(), QProcess::CrashExit);
		QCOMPARE(read(f("a.txt")), "saved\n"_ba);
		QVERIFY(!Shelf::left().isEmpty());
		struct stat info;
		QVERIFY(!stat(qPrintable(Shelf::left().first()), &info));
		QCOMPARE(info.st_mode & 0777, 0600u);
		QVERIFY(!stat(qPrintable(Shelf::folder()), &info));
		QCOMPARE(info.st_mode & 0777, 0700u);
		Shown w;
		QStringList texts;
		for (const Document *d : w->documents())
			texts += d->text();
		QCOMPARE(texts, (QStringList{"saved\n", "never saved", "also saved\n"}));	// b.txt was in another window
		QVERIFY(w.notice().contains("is here again"));
		QVERIFY(Shelf::left().isEmpty());	// it is this process's now
		QVERIFY(w->documents().at(1)->isModified());
		for (const char *name : {"b.txt", "a.txt"}) {
			w->open({url(f(QString(name)))});
			QVERIFY(w->document()->isDataRecoveryAvailable());
			QVERIFY(!messages(w->view()).isEmpty());	// KTextEditor asks what to do with them
			w->document()->recoverData();
			QVERIFY2(w.text().startsWith("changed "), qPrintable(w.text()));
		}
	}

	void aTextThatComesBackTakesTheEmptyOne()
	{
		const QString left = Shelf::folder() + "/gone-1.txt";
		write(left, "written down\nin a hurry");
		Shown w;
		QCOMPARE(w.tabs(), QStringList{"Untitled"});
		QCOMPARE(w.text(), u"written down\nin a hurry"_s);
		QCOMPARE(w->view()->cursorPosition(), Cursor(0, 0));
		QVERIFY(w->document()->isModified());
		QVERIFY(!QFile::exists(left));	// a file of this process has it now
	}

	void aTextIsKeptOnceThereIsRoomAgain()
	{
		if (!geteuid())
			QSKIP("root may write everywhere");
		const QString folder = Shelf::folder();
		const auto kept = [&] {
			return QDir(folder).entryList({"*-*.txt"}, QDir::Files).size();
		};
		Shown w;
		QVERIFY(!chmod(qPrintable(folder), 0500));	// stands for a full disk
		w->document()->insertText({0, 0}, "typed without room");
		QTest::qWait(3000);
		const int before = kept();
		QVERIFY(!chmod(qPrintable(folder), 0700));
		QCOMPARE(before, 0);
		QTRY_COMPARE_WITH_TIMEOUT(kept(), 1, 15000 * s_slow);
	}

	void changesThatKTextEditorDoesNotKeep_data()
	{
		QTest::addColumn<QString>("name");
		QTest::addColumn<bool>("here");
		QTest::newRow("a file that is not there yet") << u"new.txt"_s << true;
		QTest::newRow("a long name") << QString(120, QChar(0x639)) << true;
		QTest::newRow("an ordinary file") << u"a.txt"_s << false;
	}
	void changesThatKTextEditorDoesNotKeep()
	{
		QFETCH(QString, name);
		QFETCH(bool, here);
		Folder f;
		if (name != "new.txt")
			write(f(name), "old\n");
		Shown w({{url(f(name))}});
		w->document()->insertText({0, 0}, "changed");
		const auto kept = [] {
			const QStringList files = QDir(Shelf::folder()).entryList({"*.txt"}, QDir::Files);
			return files.isEmpty() ? QByteArray() : read(Shelf::folder() + '/' + files.first());
		};
		QTest::qWait(3000);
		QCOMPARE(kept().startsWith("changed"), here);
		QCOMPARE(Shelf::hasChanges(f(name)), !here);
		QVERIFY(w->save(w->document()));
		QVERIFY(kept().isEmpty());
	}

	void everythingInTheMenuIsThere()
	{
		Folder f;
		write(f("a.py"), "print(1)\n");
		Shown w({{url(f())}, {url(f("a.py"))}});
		Q_EMIT w->menu()->aboutToShow();
		QStringList all;
		std::function<void(const QMenu *)> read = [&](const QMenu *menu) {
			for (const QAction *a : menu->actions()) {
				all += a->text();
				if (a->menu() && a->menu()->parent() == w->menu())
					read(a->menu());
			}
		};
		read(w->menu());
		for (const QString &path : {f(), f("a.py")}) {
			const std::unique_ptr<QMenu> menu(w->tree()->menu(path));
			read(menu.get());
		}
		for (const QString &text : std::as_const(all))
			QVERIFY2(!text.contains(QRegularExpression("[\\x{80}-\\x{9f}]")), qPrintable(text + " was read in the wrong encoding"));
		for (const char *text : {"New file …", "New folder …", "Rename …", "Open another folder …", "Read the file again", "Print …", "Undo", "Redo", "Comment or not", "Indent", "Indent less", "Join the lines", "Large letters", "Small letters", "Remove spaces at the ends of lines", "Check the spelling", "Sort and more", "Kind of text", "Encoding", "Ends of lines", "Wrap long lines", "Line numbers", "Small picture of the text", "Show spaces and tabs", "Larger", "Smaller", "Usual size", "Close the folder"})
			QVERIFY2(all.contains(QString::fromUtf8(text)), text);
		for (const QToolButton *b : w->findChildren<QToolButton *>())
			QVERIFY2(!b->isVisible() || qobject_cast<QLineEdit *>(b->parent()) || !b->toolTip().isEmpty() || !b->text().isEmpty() || !b->accessibleName().isEmpty(), qPrintable(QString("A button in %1 has no name").arg(b->parent()->metaObject()->className())));
		// A shortcut that two actions share does nothing
		QHash<QString, QString> keys;
		QList<QAction *> actions = w->view()->actionCollection()->actions();
		for (QAction *a : w->findChildren<QAction *>()) {
			if (a->parent() == w.w && !a->objectName().isEmpty())
				actions += a;
		}
		for (const QAction *a : std::as_const(actions)) {
			for (const QKeySequence &k : a->shortcuts()) {
				QVERIFY2(!keys.contains(k.toString()), qPrintable(k.toString() + ": " + a->objectName() + ", " + keys.value(k.toString())));
				keys.insert(k.toString(), a->objectName());
			}
		}
		for (const char *key : {"Ctrl+Z", "Ctrl+Shift+Z", "Ctrl+C", "Ctrl+/", "Ctrl+D", "F3", "F5", "Ctrl+G", "Ctrl+H", "Ctrl+S"})
			QVERIFY2(keys.contains(key), key);
	}

	void findAndReplaceKeys()
	{
		Shown w({{url("/etc/hostname")}});
		w.key(Qt::Key_F, Qt::ControlModifier);
		QTRY_VERIFY(qobject_cast<QLineEdit *>(QApplication::focusWidget()) || QApplication::focusWidget() != w->view()->focusProxy());
		QVERIFY(QApplication::focusWidget() && !QApplication::focusWidget()->inherits("KateViewInternal"));
		w.key(Qt::Key_Escape);
		QTRY_VERIFY(QApplication::focusWidget()->inherits("KateViewInternal"));
		w.key(Qt::Key_H, Qt::ControlModifier);
		QTRY_VERIFY(!QApplication::focusWidget()->inherits("KateViewInternal"));
	}

	void filesDroppedOnTheText()
	{
		Folder f;
		write(f("a.txt"), "a\n");
		write(f("b.txt"), "b\n");
		Shown w({{url(f("a.txt"))}});
		QMimeData files;
		files.setUrls({url(f("b.txt"))});
		QWidget *on = w->view()->focusProxy() ? w->view()->focusProxy() : w->view();
		QDragEnterEvent enter({50, 50}, Qt::CopyAction, &files, Qt::LeftButton, {});
		QApplication::sendEvent(on, &enter);
		QDropEvent drop({50, 50}, Qt::CopyAction, &files, Qt::LeftButton, {});
		QApplication::sendEvent(on, &drop);
		QTRY_COMPARE(w->documents().size(), 2);
		QCOMPARE(w->document()->url(), url(f("b.txt")));
		QCOMPARE(w->documents().at(0)->text(), u"a\n"_s);
	}

	void theTerminal()
	{
		if (!QFile::exists(Terminal::plugin) || !QFile::exists(QLibraryInfo::path(QLibraryInfo::PluginsPath) + "/kf6/parts/konsolepart.so"))
			QSKIP("Konsole is not installed here");
		Folder f;
		write(f("a.txt"));
		Shown w({{url(f())}, {url(f("a.txt"))}});
		w.run("terminal");
		QVERIFY(w->terminal());
		QVERIFY(w->action("terminal")->isChecked());
		QTRY_VERIFY_WITH_TIMEOUT(w->terminal()->isAncestorOf(QApplication::focusWidget()), 5000 * s_slow);
		QTest::qWait(700 * s_slow);
		w.write("pwd > here; exit\r");
		QTRY_COMPARE_WITH_TIMEOUT(read(f("here")).trimmed(), f().toUtf8(), 10000 * s_slow);
		QTRY_VERIFY_WITH_TIMEOUT(!w->terminal(), 10000 * s_slow);
		QVERIFY(!w->action("terminal")->isChecked());
		QVERIFY(w->view()->hasFocus());
	}

	void aNarrowWindow()
	{
		Folder f;
		write(f("a.txt"));
		Shown w({{url(f())}, {url(f("a.txt"))}});
		w->resize(1000, 600);
		QTRY_VERIFY(w->tree()->isVisible());
		w->resize(560, 600);
		QTRY_VERIFY(!w->tree()->isVisible());
		w.run("sidebar");
		QVERIFY(w->tree()->isVisible());
		w.run("sidebar");
		QVERIFY(!w->tree()->isVisible());
		w->resize(1000, 600);
		w.run("sidebar");
		QTRY_VERIFY(w->tree()->isVisible());
	}

	void largeTextsAreQuick()
	{
		Folder f;
		QByteArray text;
		for (int i = 0; text.size() < 20'000'000; ++i)
			text += "192.0.2." + QByteArray::number(i % 250) + " - - [22/Dec/2026] \"GET /page/" + QByteArray::number(i) + " HTTP/1.1\" 200 512\n";
		write(f("access.log"), text);
		QElapsedTimer time;
		time.start();
		Shown w({{url(f("access.log"))}});
		const qint64 opened = time.restart();
		w.write("x");
		QCoreApplication::processEvents();
		const qint64 typed = time.restart();
		w.key(Qt::Key_End, Qt::ControlModifier);
		QCoreApplication::processEvents();
		const qint64 end = time.elapsed();
		qInfo("20 MB opened after %lld ms, a key took %lld ms, the end %lld ms", opened, typed, end);
		QVERIFY(opened < 6000 * s_slow && typed < 500 * s_slow && end < 3000 * s_slow);
		w->document()->setModified(false);
	}
};

/** Write in a file and in a text that is none, wait until both are safe, and die. */
static int crash(const QStringList &paths)
{
	Window *w = Window::openAll({{url(paths[0])}, {url(paths[1])}});
	w->document()->insertText({0, 0}, "changed ");
	w->newText()->insertText({0, 0}, "never saved");
	Window::openAll({{url(paths[2])}}, true)->document()->insertText({0, 0}, "changed ");
	const bool kept = QTest::qWaitFor([&paths] {
		const QDir folder(Shelf::folder());
		const QFileInfoList swap = folder.entryInfoList({"*.kate-swp"}, QDir::Files | QDir::Hidden, QDir::Size | QDir::Reversed);
		return !folder.entryList({"*.txt"}, QDir::Files).isEmpty() && swap.size() == 2 && swap.first().size() > 60
			&& Settings().contains("session/files") && Settings().value("recent").toStringList().contains(url(paths[2]).toString());
	}, 20000 * s_slow);
	if (!kept)
		return 1;
	return kill(getpid(), SIGKILL);
}

int main(int argc, char **argv)
{
	const bool second = argc == 5 && !qstrcmp(argv[1], "--crash");
	QTemporaryDir home;
	QProcess bus;
	if (!second) {
		s_home = home.path();
		for (const char *name : {"XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_STATE_HOME"})
			qunsetenv(name);
		qputenv("HOME", home.path().toUtf8());
		if (!QFile::exists("/run/dbus/system_bus_socket")) {	// as in a container
			bus.start("dbus-daemon", {"--session", "--nofork", "--print-address"});
			if (bus.waitForReadyRead())
				qputenv("DBUS_SYSTEM_BUS_ADDRESS", bus.readLine().trimmed());
		}
	}
	QApplication app(argc, argv);
	app.setApplicationName("valcon-editor");	// for its settings in /etc/xdg
	app.setQuitOnLastWindowClosed(false);
	s_offscreen = app.platformName() == u"offscreen";
	s_raises = app.platformName() == u"xcb";
	QLocale::setDefault(QLocale(QLocale::English, QLocale::UnitedStates));	// a10 comes after a2
	Shelf::prepare();
	if (second)
		return crash(app.arguments().mid(2));
	EditorTest test;
	const int failed = QTest::qExec(&test, argc, argv);
	bus.kill();
	bus.waitForFinished();
	return failed;
}

#include "editor_test.moc"
