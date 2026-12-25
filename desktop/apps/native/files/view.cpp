#include "view.h"

#include "look.h"
#include "model.h"

#include <KUrlMimeData>
#include <QApplication>
#include <QContextMenuEvent>
#include <QHeaderView>
#include <QLineEdit>
#include <QListView>
#include <QMimeData>
#include <QMimeDatabase>
#include <QPainter>
#include <QScrollBar>
#include <QStyledItemDelegate>
#include <QTextLayout>
#include <QTreeView>
#include <QWheelEvent>
#include <QtMath>
#include <type_traits>

static const int TILES[] = {32, 48, 64, 96, 128, 192, 256}, ROWS[] = {22, 32, 48, 64};
static const int LINES = 2;	// of a name below its picture
static const int EDGE = 4, INSIDE = 6;	// around a tile's background, and inside it

/** Draws a file with its name, and edits the name. */
class FileDelegate : public QStyledItemDelegate
{
public:
	FileDelegate(FileView *view, bool tiles)
		: QStyledItemDelegate(view), m_view(view), m_tiles(tiles)
	{
	}

	int picture = 64;
	QSize tile;

	QSize sizeHint(const QStyleOptionViewItem &option, const QModelIndex &index) const override
	{
		if (m_tiles)
			return tile;
		const QSize size = QStyledItemDelegate::sizeHint(option, index);
		return {size.width() + 12, std::max(option.fontMetrics.height() + 10, picture + 6)};
	}

	void paint(QPainter *p, const QStyleOptionViewItem &option, const QModelIndex &index) const override
	{
		p->save();
		if (index.data(FolderModel::CutRole).toBool())
			p->setOpacity(.5);
		if (m_tiles)
			paintTile(p, option, index);
		else
			paintRow(p, option, index);
		if (m_view->isTarget(index)) {
			p->setPen(QPen(option.palette.color(QPalette::Highlight), 2));
			p->setRenderHint(QPainter::Antialiasing);
			p->drawRoundedRect(QRectF(option.rect).adjusted(2, 2, -2, -2), 8, 8);
		}
		p->restore();
	}

	QWidget *createEditor(QWidget *parent, const QStyleOptionViewItem &, const QModelIndex &) const override
	{
		auto *editor = new QLineEdit(parent);
		editor->setAlignment(m_tiles ? Qt::AlignHCenter : Qt::AlignLeft);
		return editor;
	}

	void setEditorData(QWidget *widget, const QModelIndex &index) const override
	{
		auto *editor = static_cast<QLineEdit *>(widget);
		const QString name = index.data(Qt::EditRole).toString();
		if (!editor->isModified() && editor->text() != name)	// a file that grows meanwhile comes here again
			editor->setText(name);
	}

	void setModelData(QWidget *widget, QAbstractItemModel *model, const QModelIndex &index) const override
	{
		model->setData(index, static_cast<QLineEdit *>(widget)->text());
	}

	void updateEditorGeometry(QWidget *widget, const QStyleOptionViewItem &option, const QModelIndex &) const override
	{
		const QFontMetrics fm(widget->font());
		const int wanted = fm.horizontalAdvance(static_cast<QLineEdit *>(widget)->text()) + 40, high = widget->sizeHint().height();
		const int room = widget->parentWidget()->width() - 8;
		QRect r;
		if (m_tiles) {
			const int wide = std::min(std::max(wanted, option.rect.width() - 2 * EDGE), room);
			r = {option.rect.center().x() - wide / 2, option.rect.top() + EDGE + INSIDE + picture + 2, wide, high};
		} else {
			const int left = option.rect.left() + picture + 10;
			r = {left, option.rect.center().y() - high / 2, std::min(std::max(wanted, option.rect.right() - left), room - left), high};
		}
		r.moveLeft(std::clamp(r.left(), 4, std::max(4, 4 + room - r.width())));
		widget->setGeometry(r);
	}

private:
	static QColor color(const QStyleOptionViewItem &o, QPalette::ColorRole role)
	{
		return o.palette.color(QPalette::Active, o.state & QStyle::State_Selected ? QPalette::Text : role);
	}

	/** What is chosen gets light in the accent color, and its words keep theirs. Valcon's style does that for this palette. */
	static void drawGround(QPainter *p, QStyleOptionViewItem o)
	{
		o.palette.setBrush(QPalette::HighlightedText, o.palette.brush(QPalette::Text));
		const QStyle *style = o.widget ? o.widget->style() : QApplication::style();
		style->drawPrimitive(QStyle::PE_PanelItemViewItem, &o, p, o.widget);
	}

	/** What tells a film from a photo. */
	static void drawFilm(QPainter *p, const QRectF &picture)
	{
		const qreal size = std::clamp(std::min(picture.width(), picture.height()) * .36, 10., 26.);
		QRectF disc(0, 0, size, size);
		disc.moveBottomRight(picture.bottomRight() - QPointF(size, size) / 5);
		p->save();
		p->setRenderHint(QPainter::Antialiasing);
		p->setPen(Qt::NoPen);
		p->setBrush(QColor(0, 0, 0, 150));
		p->drawEllipse(disc);
		p->setBrush(Qt::white);
		p->translate(disc.center());
		p->scale(size, size);
		p->drawPolygon(QPolygonF{QPointF(-.14, -.23), QPointF(.25, 0), QPointF(-.14, .23)});
		p->restore();
	}

	/** The small picture of what is in the file, or its icon. */
	void drawPicture(QPainter *p, const QRect &room, const QModelIndex &index) const
	{
		const auto pixmap = index.data(FolderModel::PictureRole).value<QPixmap>();
		const qreal ratio = p->device()->devicePixelRatio();
		if (pixmap.isNull()) {
			// Small icons of the theme are gray lines. The large ones, made smaller, tell a folder from a file by their color.
			const auto icon = index.data(Qt::DecorationRole).value<QIcon>();
			p->setRenderHint(QPainter::SmoothPixmapTransform);
			if (room.width() < 32)
				p->drawPixmap(room, icon.pixmap(room.size() * 2, ratio));
			else
				icon.paint(p, room);
			return;
		}
		QSizeF size = QSizeF(pixmap.size()) / ratio;
		if (size.width() > room.width() || size.height() > room.height())
			size.scale(room.size(), Qt::KeepAspectRatio);
		QRectF where(QPointF(), size);
		where.moveCenter(QRectF(room).center());
		where.moveTo(QPointF(where.topLeft().toPoint()));
		p->setRenderHint(QPainter::SmoothPixmapTransform);
		p->drawPixmap(where, pixmap, QRectF(pixmap.rect()));
		if (pixmap.hasAlphaChannel())
			return;
		p->setPen(Look::tint(.14));
		p->drawRect(where.adjusted(-.5, -.5, .5, .5));	// a white picture needs an edge on a white ground
		if (room.width() >= 48 && index.data(FolderModel::ItemRole).value<KFileItem>().currentMimeType().name().startsWith(QLatin1String("video/")))
			drawFilm(p, where);
	}

	void paintTile(QPainter *p, const QStyleOptionViewItem &option, const QModelIndex &index) const
	{
		QStyleOptionViewItem o = option;
		o.index = index;
		o.rect = option.rect.adjusted(EDGE, EDGE, -EDGE, -EDGE);
		o.viewItemPosition = QStyleOptionViewItem::OnlyOne;
		o.showDecorationSelected = true;
		if (o.state & (QStyle::State_Selected | QStyle::State_MouseOver))
			drawGround(p, o);
		if (o.state & QStyle::State_HasFocus && o.state & QStyle::State_KeyboardFocusChange && !(o.state & QStyle::State_Selected)) {
			p->setPen(o.palette.color(QPalette::Highlight));
			p->setRenderHint(QPainter::Antialiasing);
			p->drawRoundedRect(QRectF(o.rect).adjusted(.5, .5, -.5, -.5), 8, 8);
		}
		const QRect inside = o.rect.adjusted(INSIDE, INSIDE, -INSIDE, -INSIDE);
		drawPicture(p, {inside.center().x() - picture / 2, inside.top(), picture, picture}, index);

		const QRect below = inside.adjusted(0, picture + 6, 0, 0);
		const QString name = index.data().toString();
		p->setFont(o.font);
		p->setPen(color(o, QPalette::Text));
		QTextLayout text(name, o.font);
		QTextOption how(Qt::AlignHCenter);
		how.setWrapMode(QTextOption::WrapAtWordBoundaryOrAnywhere);
		text.setTextOption(how);
		text.beginLayout();
		qreal y = 0;
		for (int i = 0; i < LINES; ++i) {
			QTextLine line = text.createLine();
			if (!line.isValid())
				break;
			line.setLineWidth(below.width());
			if (i == LINES - 1 && line.textStart() + line.textLength() < name.size()) {	// the end of a name says more than its middle
				const QString rest = o.fontMetrics.elidedText(name.mid(line.textStart()), Qt::ElideMiddle, below.width());
				p->drawText(QRectF(below.left(), below.top() + y, below.width(), line.height()), Qt::AlignHCenter | Qt::AlignTop | Qt::TextSingleLine, rest);
				break;
			}
			line.draw(p, QPointF(below.left(), below.top() + y) - line.position());
			y += line.height();
		}
		text.endLayout();
	}

	void paintRow(QPainter *p, const QStyleOptionViewItem &option, const QModelIndex &index) const
	{
		QStyleOptionViewItem o = option;
		initStyleOption(&o, index);
		drawGround(p, o);
		QRect inside = o.rect.adjusted(6, 0, -6, 0);
		if (index.column() == FolderModel::Name) {
			drawPicture(p, {inside.left(), inside.center().y() - picture / 2 + (picture % 2 == 0), picture, picture}, index);
			inside.setLeft(inside.left() + picture + 8);
		}
		p->setFont(o.font);
		p->setPen(color(o, index.column() == FolderModel::Name ? QPalette::Text : QPalette::PlaceholderText));
		const Qt::TextElideMode cut = index.column() == FolderModel::Name || index.column() == FolderModel::Where ? Qt::ElideMiddle : Qt::ElideRight;
		p->drawText(inside, int(o.displayAlignment & Qt::AlignHorizontal_Mask) | Qt::AlignVCenter | Qt::TextSingleLine, o.fontMetrics.elidedText(o.text, cut, inside.width()));
	}

	FileView *const m_view;
	const bool m_tiles;
};

/** What the two views do in the same way: take what is dropped, and the buttons and the wheel of the mouse. */
template<class Base>
class Dropping : public Base
{
public:
	explicit Dropping(FileView *owner)
		: Base(owner), m_owner(owner)
	{
		this->setFrameShape(QFrame::NoFrame);
		this->setSelectionMode(QAbstractItemView::ExtendedSelection);
		this->setSelectionBehavior(QAbstractItemView::SelectRows);
		this->setEditTriggers(QAbstractItemView::NoEditTriggers);
		this->setDragDropMode(QAbstractItemView::DragDrop);
		this->setDragEnabled(true);
		this->setDropIndicatorShown(false);
		this->setMouseTracking(true);
		this->setVerticalScrollMode(QAbstractItemView::ScrollPerPixel);
		this->setHorizontalScrollMode(QAbstractItemView::ScrollPerPixel);
		if constexpr (std::is_same_v<Base, QListView>) {
			this->setViewportMargins(8, 8, 8, 0);
			this->setBackgroundRole(QPalette::Base);	// the space around the icons is no frame
			this->setAutoFillBackground(true);
		}
	}

	/** Give all files their places now, so that it is known how far one can scroll. */
	void settle()
	{
		this->executeDelayedItemsLayout();
	}

protected:
	void dragEnterEvent(QDragEnterEvent *event) override
	{
		dragMoveEvent(event);
	}

	void dragMoveEvent(QDragMoveEvent *event) override
	{
		QAbstractItemView::dragMoveEvent(event);	// scrolls at the edges
		const QModelIndex i = place(event);
		const bool takes = m_owner->takes(event, i);
		m_owner->setTarget(takes ? i : QModelIndex());
		event->setAccepted(takes);
	}

	void dragLeaveEvent(QDragLeaveEvent *event) override
	{
		QAbstractItemView::dragLeaveEvent(event);
		m_owner->setTarget({});
	}

	void dropEvent(QDropEvent *event) override
	{
		this->stopAutoScroll();
		this->setState(QAbstractItemView::NoState);
		this->viewport()->update();
		const QModelIndex i = place(event);
		m_owner->setTarget({});
		if (m_owner->takes(event, i))
			Q_EMIT m_owner->dropped(event, i.data(FolderModel::ItemRole).template value<KFileItem>());
	}

	void mousePressEvent(QMouseEvent *event) override
	{
		if (event->button() == Qt::MiddleButton || event->button() == Qt::BackButton || event->button() == Qt::ForwardButton)
			m_owner->press(event, this->indexAt(event->position().toPoint()));
		else
			Base::mousePressEvent(event);
	}

	void mouseDoubleClickEvent(QMouseEvent *event) override
	{
		if (event->button() == Qt::LeftButton)
			Base::mouseDoubleClickEvent(event);
		else
			mousePressEvent(event);	// two quick clicks on "back" go back twice
	}

	void wheelEvent(QWheelEvent *event) override
	{
		if (!(event->modifiers() & Qt::ControlModifier)) {
			Base::wheelEvent(event);
			return;
		}
		m_turned += event->angleDelta().y();
		const int steps = m_turned / QWheelEvent::DefaultDeltasPerStep;
		m_turned %= QWheelEvent::DefaultDeltasPerStep;
		if (steps) {
			m_owner->setZoom(m_owner->zoom() + steps);
			Q_EMIT m_owner->zoomed();
		}
		event->accept();
	}

	void contextMenuEvent(QContextMenuEvent *event) override
	{
		const bool keyboard = event->reason() == QContextMenuEvent::Keyboard;
		const bool onFile = keyboard ? this->selectionModel()->hasSelection() : this->indexAt(event->pos()).isValid();
		Q_EMIT m_owner->menuAsked(keyboard ? m_owner->menuPlace() : event->globalPos(), onFile);
	}

	void startDrag(Qt::DropActions actions) override
	{
		if (!this->selectionModel()->hasSelection())
			return;
		Base::startDrag(actions);
	}

private:
	/** The folder under the pointer. */
	QModelIndex place(QDropEvent *event) const
	{
		const QModelIndex i = this->indexAt(event->position().toPoint());
		return i.isValid() && i.data(FolderModel::ItemRole).template value<KFileItem>().isDir() ? i.siblingAtColumn(FolderModel::Name) : QModelIndex();
	}

	FileView *const m_owner;
	int m_turned = 0;
};

FileView::FileView(FolderModel *model, QWidget *parent)
	: QStackedWidget(parent), m_model(model), m_tiles(new Dropping<QListView>(this)), m_table(new Dropping<QTreeView>(this))
{
	m_tiles->setModel(model);
	m_tiles->setItemDelegate(new FileDelegate(this, true));
	m_tiles->setViewMode(QListView::IconMode);
	m_tiles->setMovement(QListView::Static);
	m_tiles->setDragEnabled(true);	// Static turned these off
	m_tiles->viewport()->setAcceptDrops(true);
	m_tiles->setResizeMode(QListView::Adjust);
	m_tiles->setUniformItemSizes(true);
	m_tiles->setSelectionRectVisible(true);
	m_tiles->setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);

	m_table->setModel(model);
	m_table->setItemDelegate(new FileDelegate(this, false));
	m_table->setSelectionModel(m_tiles->selectionModel());
	m_table->setRootIsDecorated(false);
	m_table->setItemsExpandable(false);
	m_table->setUniformRowHeights(true);
	m_table->setAllColumnsShowFocus(true);
	QHeaderView *header = m_table->header();
	header->setStretchLastSection(false);
	header->setSectionsMovable(false);
	header->setSectionResizeMode(QHeaderView::Interactive);
	header->setSectionResizeMode(FolderModel::Name, QHeaderView::Stretch);
	header->setSectionsClickable(true);
	header->setSortIndicatorShown(true);
	header->setSortIndicator(model->sortColumn(), model->sortOrder());
	const int letter = fontMetrics().averageCharWidth();
	header->resizeSection(FolderModel::Where, letter * 30);
	header->resizeSection(FolderModel::Size, letter * 13);
	header->resizeSection(FolderModel::Modified, letter * 22);
	header->resizeSection(FolderModel::Kind, letter * 26);
	m_table->setColumnHidden(FolderModel::Where, true);
	connect(header, &QHeaderView::sectionClicked, this, [this](int column) {
		// Biggest and newest first is what people look for
		const bool same = m_model->sortColumn() == column, down = column == FolderModel::Size || column == FolderModel::Modified;
		const Qt::SortOrder order = (same ? m_model->sortOrder() == Qt::AscendingOrder : down) ? Qt::DescendingOrder : Qt::AscendingOrder;
		sort(column, order);
		Q_EMIT sorted(column, order);
	});

	for (QAbstractItemView *v : {static_cast<QAbstractItemView *>(m_tiles), static_cast<QAbstractItemView *>(m_table)}) {
		addWidget(v);
		connect(v, &QAbstractItemView::activated, this, &FileView::opened);
		v->viewport()->installEventFilter(this);
	}
	connect(selection(), &QItemSelectionModel::selectionChanged, this, &FileView::changed);
	connect(model, &QAbstractItemModel::modelReset, this, &FileView::changed);
	layOut();
}

QAbstractItemView *FileView::view() const
{
	return currentIndex() == Tiles ? static_cast<QAbstractItemView *>(m_tiles) : m_table;
}

QItemSelectionModel *FileView::selection() const
{
	return m_tiles->selectionModel();
}

FileView::Mode FileView::mode() const
{
	return Mode(currentIndex());
}

void FileView::setMode(Mode mode)
{
	if (mode == this->mode())
		return;
	const bool focus = view()->hasFocus();
	setCurrentIndex(mode);
	setFocusProxy(view());
	if (focus)
		view()->setFocus();
	layOut();
	if (const QModelIndex i = selection()->currentIndex(); i.isValid())
		view()->scrollTo(i);
}

int FileView::zoom() const
{
	return m_zoom[mode()];
}

int FileView::zoomOf(Mode mode) const
{
	return m_zoom[mode];
}

int FileView::largestZoom() const
{
	return mode() == Tiles ? int(std::size(TILES)) - 1 : int(std::size(ROWS)) - 1;
}

void FileView::setZoom(int step)
{
	setZoomOf(mode(), step);
}

void FileView::setZoomOf(Mode mode, int step)
{
	step = std::clamp(step, 0, mode == Tiles ? int(std::size(TILES)) - 1 : int(std::size(ROWS)) - 1);
	if (step == m_zoom[mode])
		return;
	const QModelIndex i = view()->indexAt({view()->viewport()->width() / 2, view()->viewport()->height() / 2});
	m_zoom[mode] = step;
	if (mode == this->mode()) {
		layOut();
		if (i.isValid())
			view()->scrollTo(i, QAbstractItemView::PositionAtCenter);
	}
}

/** Sizes that depend on the zoom, the font and the width. */
void FileView::layOut()
{
	const bool tiles = mode() == Tiles;
	auto *delegate = static_cast<FileDelegate *>(view()->itemDelegate());
	delegate->picture = tiles ? TILES[m_zoom[Tiles]] : ROWS[m_zoom[Details]];
	view()->setIconSize({delegate->picture, delegate->picture});
	m_model->setPictures(m_pictures && delegate->picture >= 32 ? qCeil(delegate->picture * devicePixelRatioF()) : 0);
	if (!tiles) {
		m_table->doItemsLayout();
		return;
	}
	const int least = std::max(delegate->picture + 40, m_tiles->fontMetrics().averageCharWidth() * 12) + 2 * (EDGE + INSIDE);
	// The list keeps the room for its scroll bar free, also while it has none
	const int bar = m_tiles->style()->pixelMetric(QStyle::PM_ScrollBarExtent, nullptr, m_tiles);
	const int room = std::max(least, std::min(m_tiles->viewport()->width(), m_tiles->maximumViewportSize().width() - bar) - 1);
	const QSize tile(room / (room / least), delegate->picture + LINES * m_tiles->fontMetrics().lineSpacing() + 2 * (EDGE + INSIDE) + 8);
	if (tile != delegate->tile) {
		delegate->tile = tile;
		m_tiles->setGridSize(tile);
	}
}

void FileView::resizeEvent(QResizeEvent *event)
{
	QStackedWidget::resizeEvent(event);
}

/** Where it is narrow, the names need the room more than the other columns do. */
void FileView::fitColumns()
{
	const int letter = fontMetrics().averageCharWidth();
	const int room = m_table->viewport()->width() - (m_table->isColumnHidden(FolderModel::Where) ? 0 : letter * 30);
	const struct {
		int column, least;
	} last[] = {{FolderModel::Kind, 95}, {FolderModel::Modified, 62}, {FolderModel::Size, 38}};
	for (const auto &c : last) {
		if (const bool hide = room < letter * c.least; hide != m_table->isColumnHidden(c.column))
			m_table->setColumnHidden(c.column, hide);
	}
}

bool FileView::eventFilter(QObject *watched, QEvent *event)
{
	// Only now is it certain whether there is a scroll bar
	if (event->type() == QEvent::Resize && watched == m_tiles->viewport() && mode() == Tiles)
		layOut();
	if (event->type() == QEvent::Resize && watched == m_table->viewport())
		fitColumns();
	return QStackedWidget::eventFilter(watched, event);
}

void FileView::changeEvent(QEvent *event)
{
	if (event->type() == QEvent::FontChange || event->type() == QEvent::DevicePixelRatioChange)
		QMetaObject::invokeMethod(this, &FileView::layOut, Qt::QueuedConnection);
	QStackedWidget::changeEvent(event);
}

void FileView::sort(int column, Qt::SortOrder order)
{
	m_model->sort(column, order);
	m_table->header()->setSortIndicator(m_model->sortColumn(), m_model->sortOrder());
}

bool FileView::showsPictures() const
{
	return m_pictures;
}

void FileView::setShowPictures(bool show)
{
	if (show == m_pictures)
		return;
	m_pictures = show;
	layOut();
	view()->viewport()->update();
}

void FileView::setShowWhere(bool show)
{
	m_table->setColumnHidden(FolderModel::Where, !show);
	fitColumns();
}

// What is chosen

KFileItemList FileView::chosen() const
{
	KFileItemList items;
	const QModelIndexList rows = selection()->selectedRows(FolderModel::Name);
	items.reserve(rows.size());
	for (const QModelIndex &i : rows)
		items.append(m_model->item(i));
	return items;
}

KFileItem FileView::current() const
{
	return m_model->item(selection()->currentIndex());
}

void FileView::choose(const QList<QUrl> &urls)
{
	const QList<int> rows = m_model->rows(urls);
	if (rows.isEmpty())
		return;
	QModelIndex first;
	for (int i = 0; i < urls.size() && !first.isValid(); ++i)
		first = m_model->find(urls[i]);
	QItemSelection all;	// neighbors in one piece: Qt is slow with thousands of them
	for (int from = 0, to = 0; from < rows.size(); from = ++to) {
		while (to + 1 < rows.size() && rows[to + 1] == rows[to] + 1)
			++to;
		all.select(m_model->index(rows[from], 0), m_model->index(rows[to], FolderModel::Columns - 1));
	}
	selection()->setCurrentIndex(first, QItemSelectionModel::NoUpdate);
	selection()->select(all, QItemSelectionModel::ClearAndSelect);
	view()->scrollTo(first);
}

void FileView::step(int by)
{
	const QModelIndex next = m_model->index(selection()->currentIndex().row() + by, FolderModel::Name);
	if (!next.isValid())
		return;
	selection()->setCurrentIndex(next, QItemSelectionModel::ClearAndSelect | QItemSelectionModel::Rows);
	view()->scrollTo(next);
}

void FileView::chooseAll()
{
	view()->selectAll();
}

void FileView::invert()
{
	if (const int n = m_model->rowCount())
		selection()->select({m_model->index(0, 0), m_model->index(n - 1, FolderModel::Columns - 1)}, QItemSelectionModel::Toggle);
}

void FileView::rename()
{
	const QModelIndexList chosen = selection()->selectedRows(FolderModel::Name);
	if (chosen.size() != 1)
		return;
	const QModelIndex i = chosen.first();
	selection()->setCurrentIndex(i, QItemSelectionModel::NoUpdate);
	view()->scrollTo(i);
	view()->edit(i);
	auto *editor = qobject_cast<QLineEdit *>(view()->indexWidget(i));
	if (!editor)
		return;
	// The ending stays, unless someone goes there on purpose
	const QString name = editor->text();
	const bool folder = m_model->item(i).isDir();
	const qsizetype ending = folder ? 0 : QMimeDatabase().suffixForFileName(name).size();
	qsizetype dot = ending ? name.size() - ending - 1 : name.lastIndexOf(QLatin1Char('.'));
	if (dot <= 0 || folder)
		dot = name.size();
	editor->setSelection(0, int(dot));
}

QUrl FileView::top() const
{
	return m_model->item(view()->indexAt({view()->viewport()->width() / 2, 10})).url();
}

int FileView::scrolled() const
{
	return view()->verticalScrollBar()->value();
}

void FileView::scrollBack(int position)
{
	if (mode() == Tiles)
		static_cast<Dropping<QListView> *>(m_tiles)->settle();
	else
		static_cast<Dropping<QTreeView> *>(m_table)->settle();
	view()->verticalScrollBar()->setValue(position);
}

QPoint FileView::menuPlace() const
{
	const QWidget *viewport = view()->viewport();
	const QModelIndex i = selection()->currentIndex();
	QPoint where(20, 20);
	if (i.isValid() && selection()->isSelected(i)) {
		const QRect r = view()->visualRect(i.siblingAtColumn(FolderModel::Name));
		if (viewport->rect().intersects(r))
			where = {r.left() + std::min(r.width() / 2, 60), r.center().y()};
	}
	return viewport->mapToGlobal(where);
}

// The mouse

void FileView::press(QMouseEvent *event, const QModelIndex &index)
{
	const KFileItem item = m_model->item(index);
	if (event->button() == Qt::BackButton)
		Q_EMIT back();
	else if (event->button() == Qt::ForwardButton)
		Q_EMIT forward();
	else if (item.isDir())
		Q_EMIT tabAsked(item.targetUrl());
}

bool FileView::isTarget(const QModelIndex &index) const
{
	return m_target.isValid() && index.row() == m_target.row();
}

void FileView::setTarget(const QModelIndex &index)
{
	if (m_target == index)
		return;
	m_target = index;
	view()->viewport()->update();
}

/** Whether something can be dropped there. */
bool FileView::takes(const QDropEvent *event, const QModelIndex &index) const
{
	const QList<QUrl> urls = KUrlMimeData::urlsFromMimeData(event->mimeData());
	if (urls.isEmpty())
		return false;
	const QUrl folder = index.isValid() ? m_model->item(index).url() : m_model->url();
	if (!index.isValid() && m_model->folder().isNull())
		return false;
	// A hand that slips a little must not ask what to do with a file that stays where it is
	const bool plain = !(event->modifiers() & Qt::ControlModifier);	// with Shift, it is moved to where it is
	for (const QUrl &url : urls) {
		if (url.matches(folder, QUrl::StripTrailingSlash) || (plain && url.adjusted(QUrl::RemoveFilename | QUrl::StripTrailingSlash).matches(folder, QUrl::StripTrailingSlash)))
			return false;
	}
	return true;
}
