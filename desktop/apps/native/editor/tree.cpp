#include "tree.h"

#include "look.h"

#include <KIO/OpenFileManagerWindowJob>
#include <QBoxLayout>
#include <QClipboard>
#include <QCollator>
#include <QDir>
#include <QFileSystemModel>
#include <QGuiApplication>
#include <QHeaderView>
#include <QKeyEvent>
#include <QMenu>
#include <QPushButton>
#include <QSortFilterProxyModel>
#include <QTreeView>

/** Folders come first, "2" comes before "10", and names can't pretend. */
class Order : public QSortFilterProxyModel
{
public:
	explicit Order(QFileSystemModel *files, QObject *parent)
		: QSortFilterProxyModel(parent), m_files(files)
	{
		m_collator.setNumericMode(true);
		m_collator.setCaseSensitivity(Qt::CaseInsensitive);
		setSourceModel(files);
	}
	QVariant data(const QModelIndex &index, int role) const override
	{
		const QVariant value = QSortFilterProxyModel::data(index, role);
		switch (role) {
		case Qt::DisplayRole:
			return Look::plain(value.toString());
		case Qt::ToolTipRole:
			return {};
		}
		return value;
	}

protected:
	bool lessThan(const QModelIndex &a, const QModelIndex &b) const override
	{
		if (const bool folder = m_files->isDir(a); folder != m_files->isDir(b))
			return folder;
		return m_collator.compare(m_files->fileName(a), m_files->fileName(b)) < 0;
	}
	bool filterAcceptsRow(int row, const QModelIndex &parent) const override
	{
		const QString name = m_files->fileName(m_files->index(row, 0, parent));
		return name != QLatin1String(".git") && name != QLatin1String(".hg") && name != QLatin1String(".svn") && name != QLatin1String("__pycache__");
	}

private:
	QFileSystemModel *m_files;
	QCollator m_collator;
};

Tree::Tree(QWidget *parent)
	: QWidget(parent), m_files(new QFileSystemModel(this)), m_order(new Order(m_files, this)), m_view(new QTreeView), m_none(new QWidget)
{
	m_files->setFilter(QDir::AllEntries | QDir::Hidden | QDir::NoDotAndDotDot);
	m_view->setModel(m_order);
	m_view->setHeaderHidden(true);
	for (int c = 1; c < m_files->columnCount(); ++c)
		m_view->hideColumn(c);
	m_view->setFrameShape(QFrame::NoFrame);
	m_view->setUniformRowHeights(true);
	m_view->setIndentation(14);
	m_view->setEditTriggers(QAbstractItemView::NoEditTriggers);
	m_view->installEventFilter(this);
	m_view->setExpandsOnDoubleClick(false);
	m_view->setContextMenuPolicy(Qt::CustomContextMenu);
	m_view->sortByColumn(0, Qt::AscendingOrder);
	m_view->header()->setStretchLastSection(true);

	auto *open = new QPushButton(QIcon::fromTheme(QStringLiteral("folder-open")), QStringLiteral("Open a folder …"));
	connect(open, &QPushButton::clicked, this, &Tree::folderAsked);
	auto *none = Look::column(8);
	none->addWidget(Look::label(QStringLiteral("Open a folder to see its files here, to find one by its name, and to search in all of them."), Look::Normal, true));
	none->addWidget(open);
	none->addStretch(1);
	m_none->setLayout(none);

	auto *layout = Look::column(0);
	layout->addWidget(m_view, 1);
	layout->addWidget(m_none, 1);
	setLayout(layout);
	m_view->hide();
	m_view->viewport()->setAutoFillBackground(false);	// it stands on the ground of the list
	// The place of a file is only there once its folder was read
	connect(m_files, &QFileSystemModel::directoryLoaded, this, [this](const QString &folder) {
		if (m_current.startsWith(folder + QLatin1Char('/')))
			setCurrent(m_current);
	});

	connect(m_view, &QTreeView::clicked, this, [this](const QModelIndex &index) {
		if (QGuiApplication::keyboardModifiers() == Qt::NoModifier)
			act(index);
	});
	connect(m_view, &QTreeView::customContextMenuRequested, this, [this](const QPoint &where) {
		const QModelIndex index = m_view->indexAt(where);
		QMenu *m = menu(index.isValid() ? path(index) : m_folder);
		m->setAttribute(Qt::WA_DeleteOnClose);
		m->popup(m_view->viewport()->mapToGlobal(where));
	});
}

void Tree::setFolder(const QString &folder)
{
	if (folder == m_folder)
		return;
	m_folder = folder;
	m_view->setVisible(!folder.isEmpty());
	m_none->setVisible(folder.isEmpty());
	if (!folder.isEmpty())
		m_view->setRootIndex(m_order->mapFromSource(m_files->setRootPath(folder)));
}

QString Tree::folder() const
{
	return m_folder;
}

QTreeView *Tree::view() const
{
	return m_view;
}

QString Tree::path(const QModelIndex &index) const
{
	return m_files->filePath(m_order->mapToSource(index));
}

void Tree::setCurrent(const QString &path)
{
	m_current = path;
	if (m_folder.isEmpty() || !path.startsWith(m_folder + QLatin1Char('/')) || !QFileInfo::exists(path)) {
		m_view->clearSelection();
		m_view->setCurrentIndex({});
		return;
	}
	const QModelIndex index = m_order->mapFromSource(m_files->index(path));
	if (index.isValid() && index != m_view->currentIndex()) {
		m_view->setCurrentIndex(index);
		m_view->scrollTo(index);
	}
}

/** Open the file, or open and close the folder. */
void Tree::act(const QModelIndex &index)
{
	if (!index.isValid())
		return;
	if (m_files->isDir(m_order->mapToSource(index)))
		m_view->setExpanded(index, !m_view->isExpanded(index));
	else
		Q_EMIT chosen(path(index));
}

bool Tree::eventFilter(QObject *watched, QEvent *event)
{
	if (event->type() == QEvent::KeyPress) {
		const auto *key = static_cast<QKeyEvent *>(event);
		const QModelIndex index = m_view->currentIndex();
		if (index.isValid() && !(key->modifiers() & ~Qt::KeypadModifier)) {
			switch (key->key()) {
			case Qt::Key_Return:
			case Qt::Key_Enter:
				act(index);
				return true;
			case Qt::Key_F2:
				Q_EMIT renameAsked(path(index));
				return true;
			case Qt::Key_Delete:
				Q_EMIT trashAsked(path(index));
				return true;
			}
		}
	}
	return QWidget::eventFilter(watched, event);
}

/** The menu for a file, or for a folder with what is in it. */
QMenu *Tree::menu(const QString &path)
{
	auto *m = new QMenu(this);
	const QFileInfo info(path);
	const QString folder = info.isDir() ? path : info.path();
	const auto add = [m](const char *icon, const char *text, std::function<void()> then) {
		return m->addAction(QIcon::fromTheme(QString::fromLatin1(icon)), QString::fromLatin1(text), m, [then = std::move(then)] {
			then();
		});
	};
	if (!info.isDir()) {
		add("document-open", "Open", [this, path] {
			Q_EMIT chosen(path);
		});
		m->addSeparator();
	}
	add("document-new", "New file …", [this, folder] {
		Q_EMIT newFileAsked(folder);
	});
	add("folder-new", "New folder …", [this, folder] {
		Q_EMIT newFolderAsked(folder);
	});
	m->addSeparator();
	add("edit-copy-path", "Copy the path", [path] {
		QGuiApplication::clipboard()->setText(path);
	});
	add("document-open-folder", "Show in the file manager", [path] {
		KIO::highlightInFileManager({QUrl::fromLocalFile(path)});
	});
	if (path != m_folder) {
		m->addSeparator();
		add("edit-rename", "Rename …", [this, path] {
			Q_EMIT renameAsked(path);
		})->setShortcut(Qt::Key_F2);
		add("user-trash", "Move to the trash", [this, path] {
			Q_EMIT trashAsked(path);
		})->setShortcut(Qt::Key_Delete);
	} else {
		m->addSeparator();
		add("document-open-folder", "Open another folder …", [this] {
			Q_EMIT folderAsked();
		});
	}
	return m;
}
