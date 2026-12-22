/* What the file manager remembers, in ~/.config/valcon/files.conf. */
#pragma once
#include <QSettings>

class Settings : public QSettings
{
public:
	Settings()
		: QSettings(QStringLiteral("valcon"), QStringLiteral("files"))
	{
	}
};
