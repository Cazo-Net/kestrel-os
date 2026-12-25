/* Valcon Files: one process for all its windows, so that the second one opens at once. */
#include "look.h"
#include "quiet.h"
#include "service.h"
#include "window.h"

#include <KDBusService>
#include <QApplication>
#include <QCommandLineParser>
#include <QDir>
#include <QTimer>

using namespace std::chrono_literals;

static const QString SELECT = QStringLiteral("select"), DAEMON = QStringLiteral("daemon"), NEW = QStringLiteral("new-window");

static void describe(QCommandLineParser &parser)
{
	parser.setApplicationDescription(QStringLiteral("Look at folders and work with files."));
	parser.addHelpOption();
	parser.addOption({SELECT, QStringLiteral("Show the files in their folders, and choose them there.")});
	parser.addOption({NEW, QStringLiteral("Open a new window. This is what it always does.")});
	parser.addOption({DAEMON, QStringLiteral("Open no window, and wait for another program to ask for one.")});
	parser.addPositionalArgument(QStringLiteral("folder"), QStringLiteral("A folder, a file or an address. Without one, the first page opens, with your folders and disks."), QStringLiteral("[folder …]"));
}

static void act(const QCommandLineParser &parser, const QString &here)
{
	if (parser.isSet(DAEMON))
		return;
	QList<QUrl> urls;
	for (const QString &text : parser.positionalArguments())
		urls += QUrl::fromUserInput(text, here, QUrl::AssumeLocalFile);
	if (parser.isSet(SELECT) && !urls.isEmpty())
		Files::show(urls);
	else
		Files::open(urls);
}

int main(int argc, char **argv)
{
	leaveQuietly();
	QApplication app(argc, argv);
	app.setOrganizationDomain(QStringLiteral("cazonet.com"));
	app.setApplicationName(QStringLiteral("valcon-files"));
	app.setApplicationDisplayName(QStringLiteral("Valcon Files"));
	app.setDesktopFileName(QStringLiteral("valcon-files"));
	Look::english();
	QCommandLineParser parser;
	describe(parser);
	parser.process(app);

	// A second start ends here, after it told the first one what to open
	KDBusService service(KDBusService::Unique | KDBusService::NoExitOnFailure);
	QObject::connect(&service, &KDBusService::activateRequested, &app, [](const QStringList &arguments, const QString &here) {
		QCommandLineParser again;
		describe(again);
		again.parse(arguments);
		act(again, here);
	});
	new FileManager1(&app);
	act(parser, QDir::currentPath());
	QTimer::singleShot(20s, &app, [] {	// nobody asked for anything
		const QWidgetList all = QApplication::topLevelWidgets();
		if (std::none_of(all.begin(), all.end(), [](const QWidget *w) {
				return w->isVisible();
			}))
			QCoreApplication::quit();
	});
	return app.exec();
}
