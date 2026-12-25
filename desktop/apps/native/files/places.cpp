#include "places.h"

#include <QDBusObjectPath>
#include <QDir>
#include <QEvent>
#include <Solid/Device>
#include <Solid/GenericInterface>
#include <Solid/StorageAccess>
#include <Solid/StorageVolume>

static const int ICON = 22;

/** The other half of an encrypted disk that is open: it is two for udisks, the one with the password and the one with the files. */
static Solid::Device half(const Solid::Device &device, const char *name)
{
	const auto *all = device.as<Solid::GenericInterface>();
	const QString path = all ? all->property(QString::fromLatin1(name)).value<QDBusObjectPath>().path() : QString();
	return path.size() > 1 ? Solid::Device(path) : Solid::Device();
}

QVariant PlacesModel::data(const QModelIndex &index, int role) const
{
	if (role == HiddenRole && index.isValid() && isDevice(index)) {
		// Only the half with the password can be ejected: it is locked and switched off then. So show that one, and not both
		const Solid::Device locked = half(deviceForIndex(index), "CryptoBackingDevice");
		if (const auto *disk = locked.as<Solid::StorageAccess>(); disk && !disk->isIgnored())
			return true;
	}
	if (role == Qt::DisplayRole && index.isValid() && isDevice(index)) {
		const Solid::Device files = half(deviceForIndex(index), "CleartextDevice");
		if (const auto *volume = files.as<Solid::StorageVolume>(); volume && !volume->label().isEmpty())
			return volume->label();
	}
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

QString PlacesModel::removable(const QUrl &folder) const
{
	for (int row = 0; row < rowCount(); ++row) {
		const QModelIndex i = index(row, 0);
		if (groupType(i) != RemovableDevicesType || isHidden(i))
			continue;
		const Solid::Device device = deviceForIndex(i), files = half(device, "CleartextDevice");
		if (const auto *disk = device.as<Solid::StorageAccess>(); disk && disk->isAccessible() && QUrl::fromLocalFile(disk->filePath()).matches(folder, QUrl::StripTrailingSlash))
			return files.isValid() ? files.udi() : device.udi();
	}
	return {};
}

bool PlacesModel::hasSystem(const QString &disk)
{
	const QDir top(disk);
	QStringList folders = top.entryList(QDir::Dirs | QDir::NoDotAndDotDot | QDir::Hidden);	// with Btrfs it is one folder further down
	folders.prepend(QStringLiteral("."));
	for (const QString &folder : folders) {
		for (const char *file : {"etc/os-release", "usr/lib/os-release", "etc/fstab"}) {
			const QFileInfo info(top.filePath(folder + QLatin1Char('/') + QLatin1String(file)));
			if (info.isSymLink() || info.exists())	// the link would lead to this computer, or nowhere
				return true;
		}
	}
	return false;
}

void PlacesModel::keep(const QString &name, const QUrl &folder)
{
	for (int row = 0; row < rowCount(); ++row) {
		if (url(index(row, 0)).matches(folder, QUrl::StripTrailingSlash))
			return;
	}
	addPlace(name, folder, QStringLiteral("folder-remote"));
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
			Q_EMIT leaving(QUrl::fromLocalFile(disk->filePath()), model->text(index));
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
