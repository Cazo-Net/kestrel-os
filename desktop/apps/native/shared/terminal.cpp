#include "terminal.h"

#include <KShell>
#include <QPluginLoader>

QString Terminal::plugin = QStringLiteral("/usr/lib/valcon-apps/valcon-terminal.so");

Terminal *Terminal::make(QWidget *parent)
{
	auto *maker = qobject_cast<TerminalMaker *>(QPluginLoader(plugin).instance());
	return maker ? maker->make(parent) : nullptr;
}

QString Terminal::command(const QString &folder)
{
	for (const QChar c : folder) {
		// The terminal acts on such a character even inside quotes: Ctrl+C would end this line, and what follows would run
		if (c.category() == QChar::Other_Control)
			return {};
	}
	return QStringLiteral(" cd -- ") + KShell::quoteArg(folder) + QLatin1Char('\r');
}
