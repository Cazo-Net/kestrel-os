#include "places.h"

#include <QEvent>
#include <Solid/Device>
#include <Solid/StorageAccess>

static const int ICON = 22;

QVariant PlacesModel::data(const QModelIndex &index, int role) const
{
	if ((role == Qt::DisplayRole || role == Qt::DecorationRole) && index.isValid() && isDevice(index)) {
		const Solid::Device device = deviceForIndex(index);
		if (const auto *disk = device.as<Solid::StorageAccess>(); disk && disk->isAccessible()) {
			if (role == Qt::DecorationRole)	// without KDE's green check for "connected"
				return QIcon::fromTheme(device.icon());
			if (disk->filePath() == QLatin1String("/"))
				return QStringLiteral("System disk");
		}
	}
	return KFilePlacesModel::data(index, role);
}

QString PlacesModel::plain(const QString &message)
{
	// Both come from tools below KDE, in English also on a German computer
	if (message.contains(QLatin1String("Failed to activate device: Incorrect passphrase")) || message.contains(QLatin1String("Failed to activate device: Operation not permitted")))
		return QStringLiteral("That password is wrong. Open the disk again to try another one.");
	if (message.contains(QLatin1String("wrong fs type")) || message.contains(QLatin1String("unknown filesystem type")))
		return QStringLiteral("This disk can't be read. It is damaged, or it was formatted in a way that this system does not know. "
							  "If another computer can still read it, copy its files there first.");
	return message;
}

Places::Places(KFilePlacesModel *model, QWidget *parent)
	: KFilePlacesView(parent)
{
	setModel(model);
	setAutoResizeItemsEnabled(false);
	setIconSize({ICON, ICON});
	setShowAll(false);
	setDropOnPlaceEnabled(true);
	setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
	setMinimumWidth(130);
	setAccessibleName(QStringLiteral("Places"));
	color();
	setTeardownFunction([this, model](const QModelIndex &index) {
		const Solid::Device device = model->deviceForIndex(index);
		if (const auto *disk = device.as<Solid::StorageAccess>(); disk && disk->isAccessible())
			Q_EMIT leaving(QUrl::fromLocalFile(disk->filePath()));
		model->requestTeardown(index);
	});
}

/** The place that the window shows is lit, and its name keeps its color. Valcon's style does that for such a palette. */
void Places::color()
{
	QPalette colors = palette();
	if (colors.brush(QPalette::HighlightedText) == colors.brush(QPalette::Text))
		return;
	for (const auto group : {QPalette::Active, QPalette::Inactive})
		colors.setBrush(group, QPalette::HighlightedText, colors.brush(group, QPalette::Text));
	setPalette(colors);
}

void Places::changeEvent(QEvent *event)
{
	KFilePlacesView::changeEvent(event);
	if (event->type() == QEvent::PaletteChange)
		color();
}
