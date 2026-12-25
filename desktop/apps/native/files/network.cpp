#include "network.h"

#include "settings.h"

#include <KProtocolManager>

static const QString SMB = QStringLiteral("smb");

static QString key(const QUrl &url)
{
	return QStringLiteral("names/") + url.host();
}

QUrl Network::address(const QString &typed)
{
	QString text = typed.trimmed();
	if (text.contains(QLatin1String("://"))) {
		const QUrl url(text);
		return url.isValid() && !url.isLocalFile() && !url.host().isEmpty() && KProtocolManager::supportsListing(url) ? url : QUrl();
	}
	text.replace(QLatin1Char('\\'), QLatin1Char('/'));
	while (text.startsWith(QLatin1Char('/')))
		text.remove(0, 1);
	QUrl url;
	url.setScheme(SMB);
	url.setHost(text.section(QLatin1Char('/'), 0, 0));
	url.setPath(QLatin1Char('/') + text.section(QLatin1Char('/'), 1));
	return url.isValid() && !url.host().isEmpty() ? url : QUrl();
}

QUrl Network::withName(const QUrl &url)
{
	QUrl named = url;
	if (url.scheme() == SMB && !url.host().isEmpty() && url.userName().isEmpty())
		named.setUserName(Settings().value(key(url)).toString());
	return named;
}

void Network::rememberName(const QUrl &url)
{
	if (url.scheme() == SMB && !url.host().isEmpty() && !url.userName().isEmpty())
		Settings().setValue(key(url), url.userName());
}

bool Network::isOverview(const QUrl &url)
{
	return url.host().isEmpty() && url.path().size() < 2 && (url.scheme() == SMB || url.scheme() == QLatin1String("remote"));
}
