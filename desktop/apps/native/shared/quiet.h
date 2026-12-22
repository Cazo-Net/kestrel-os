/* Qt 6.8 ends nearly every program with lines such as "QThreadStorage: Thread 0x5597522f14c0 exited
 * after QThreadStorage 9 destroyed". They mean nothing, and in a terminal they look like a fault. */
#pragma once
#include <QString>
#include <QtLogging>

inline void leaveQuietly()
{
	static QtMessageHandler others;
	others = qInstallMessageHandler([](QtMsgType type, const QMessageLogContext &context, const QString &text) {
		if (!text.startsWith(QLatin1String("QThreadStorage: Thread")))
			others(type, context, text);
	});
}
