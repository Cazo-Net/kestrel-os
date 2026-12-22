#include "rights.h"

#include <QDBusArgument>
#include <QDBusConnection>
#include <QDBusMessage>
#include <QDBusPendingCallWatcher>
#include <QEventLoop>
#include <QFile>
#include <QFileInfo>
#include <QMap>

#include <cerrno>
#include <climits>
#include <unistd.h>

using namespace Qt::StringLiterals;

/** Something to say to polkit, which knows who may do what. */
static QDBusMessage polkit(const QString &what)
{
	return QDBusMessage::createMethodCall(u"org.freedesktop.PolicyKit1"_s, u"/org/freedesktop/PolicyKit1/Authority"_s, u"org.freedesktop.PolicyKit1.Authority"_s, what);
}

Rights::~Rights()
{
	if (m_given.isEmpty())
		return;
	QDBusMessage back = polkit(u"RevokeTemporaryAuthorizationById"_s);
	back << m_given;
	QDBusConnection::systemBus().asyncCall(back);
}

bool Rights::needed(const QString &file)
{
	const QFileInfo info(file);
	const QString path = info.exists() ? file : info.absolutePath();
	return access(QFile::encodeName(path).constData(), W_OK) && errno == EACCES;
}

bool Rights::ask()
{
	const QDBusConnection bus = QDBusConnection::systemBus();
	QDBusArgument who, more;
	who.beginStructure();
	who << u"system-bus-name"_s << QVariantMap{{u"name"_s, bus.baseService()}};
	who.endStructure();
	more.beginMap(QMetaType::fromType<QString>(), QMetaType::fromType<QString>());
	more.endMap();
	QDBusMessage question = polkit(u"CheckAuthorization"_s);
	question << QVariant::fromValue(who) << u"com.cazonet.valcon.editor.save"_s << QVariant::fromValue(more) << 1u /* ask the user */ << QString();

	const QDBusPendingCall answer = bus.asyncCall(question, INT_MAX);
	if (!answer.isFinished()) {
		const QDBusPendingCallWatcher watcher(answer);
		QEventLoop wait;
		QObject::connect(&watcher, &QDBusPendingCallWatcher::finished, &wait, &QEventLoop::quit);
		wait.exec();
	}
	if (!answer.isFinished())	// the editor ends
		return false;
	if (answer.isError())
		return true;
	const auto result = answer.reply().arguments().value(0).value<QDBusArgument>();
	bool yes = false, open = false;
	QMap<QString, QString> details;
	result.beginStructure();
	result >> yes >> open >> details;
	result.endStructure();
	m_given = details.value(u"polkit.temporary_authorization_id"_s);
	return yes;
}
