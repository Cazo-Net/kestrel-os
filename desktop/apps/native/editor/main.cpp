/* Valcon Editor: one process for all its windows, so that the second one opens at once. */
#include "look.h"
#include "quiet.h"
#include "shelf.h"
#include "window.h"

#include <KDBusService>
#include <KTextEditor/Application>
#include <KTextEditor/Document>
#include <KTextEditor/Editor>
#include <QApplication>
#include <QCommandLineParser>
#include <QDir>

static const QString LINE = QStringLiteral("line"), COLUMN = QStringLiteral("column"), NEW = QStringLiteral("new-window"), WAIT = QStringLiteral("wait");

static void describe(QCommandLineParser &parser)
{
	parser.setApplicationDescription(QStringLiteral("Write text and code."));
	parser.addHelpOption();
	parser.addOption({{QStringLiteral("l"), LINE}, QStringLiteral("Go to this line."), QStringLiteral("number")});
	parser.addOption({{QStringLiteral("c"), COLUMN}, QStringLiteral("Go to this column."), QStringLiteral("number")});
	parser.addOption({{QStringLiteral("n"), NEW}, QStringLiteral("Open a new window.")});
	parser.addOption({{QStringLiteral("w"), WAIT}, QStringLiteral("End only when the window is closed. For programs that wait for a text, such as git.")});
	parser.addPositionalArgument(QStringLiteral("file"), QStringLiteral("A file, name:line or name:line:column, a folder, or an address. Without one, what was open the last time opens."), QStringLiteral("[file …]"));
}

static void act(const QCommandLineParser &parser, const QString &here)
{
	QList<Target> targets;
	for (const QString &text : parser.positionalArguments())
		targets += Target::from(text, here);
	if (!targets.isEmpty() && (parser.isSet(LINE) || parser.isSet(COLUMN)))
		targets.last().at = {std::max(0, parser.value(LINE).toInt() - 1), std::max(0, parser.value(COLUMN).toInt() - 1)};
	Window::openAll(targets, parser.isSet(NEW));
}

/** What a text asks of the program around it. */
class Host : public QObject
{
	Q_OBJECT
public:
	Q_INVOKABLE bool closeDocument(KTextEditor::Document *document)
	{
		for (Window *w : Window::all()) {
			if (w->documents().contains(document))
				return w->discard(document);
		}
		return false;
	}
};

int main(int argc, char **argv)
{
	leaveQuietly();
	QApplication app(argc, argv);
	app.setOrganizationDomain(QStringLiteral("cazonet.com"));
	app.setApplicationName(QStringLiteral("valcon-editor"));
	app.setApplicationDisplayName(QStringLiteral("Valcon Editor"));
	app.setDesktopFileName(QStringLiteral("valcon-editor"));
	Look::english();
	QCommandLineParser parser;
	describe(parser);
	parser.process(app);

	// A second start ends here, after it told the first one what to open. A program that waits gets a process of its own
	const bool own = parser.isSet(WAIT);
	KDBusService service((own ? KDBusService::Multiple : KDBusService::Unique) | KDBusService::NoExitOnFailure);
	QObject::connect(&service, &KDBusService::activateRequested, &app, [](const QStringList &arguments, const QString &here) {
		QCommandLineParser again;
		describe(again);
		again.parse(arguments);
		act(again, here);
	});
	Host host;
	KTextEditor::Application application(&host);
	KTextEditor::Editor::instance()->setApplication(&application);
	Shelf::prepare();
	act(parser, QDir::currentPath());
	const int result = app.exec();
	KTextEditor::Editor::instance()->setApplication(nullptr);
	return result;
}

#include "main.moc"
