#include "places.h"

#include <KFilePlacesModel>
#include <QPainter>
#include <Solid/Device>
#include <Solid/StorageAccess>

static const int ICON = 22, MARGIN = 4;	// the view adds this much to the height of an icon or a line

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
	setTeardownFunction([this, model](const QModelIndex &index) {
		const Solid::Device device = model->deviceForIndex(index);
		if (const auto *disk = device.as<Solid::StorageAccess>(); disk && disk->isAccessible())
			Q_EMIT leaving(QUrl::fromLocalFile(disk->filePath()));
		model->requestTeardown(index);
	});
}

/** A bar marks the place that the window shows, as in the lists of Valcon's other apps. */
void Places::paintEvent(QPaintEvent *event)
{
	KFilePlacesView::paintEvent(event);
	const QModelIndexList chosen = selectedIndexes();
	if (chosen.isEmpty())
		return;
	QRect r = visualRect(chosen.first());
	r.setTop(r.bottom() + 1 - std::max(ICON, fontMetrics().height()) - MARGIN);	// above it can be the heading of its group
	QPainter(viewport()).fillRect(r.left(), r.top(), 3, r.height(), palette().color(QPalette::Highlight));
}
