#include "places.h"

#include <KFilePlacesModel>
#include <QEvent>
#include <Solid/Device>
#include <Solid/StorageAccess>

static const int ICON = 22;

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
