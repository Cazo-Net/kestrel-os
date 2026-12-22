/* What the editor remembers, in ~/.config/valcon/editor.conf. How text looks and behaves is in KTextEditor's own file. */
#pragma once
#include <QSettings>

class Settings : public QSettings
{
public:
	Settings()
		: QSettings(QStringLiteral("valcon"), QStringLiteral("editor"))
	{
	}
};
