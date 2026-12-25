/* The list of places on the left: the user's folders, disks and servers. */
#pragma once
#include <KFilePlacesModel>
#include <KFilePlacesView>

/** KDE's list of places, in words that everyone knows. */
class PlacesModel : public KFilePlacesModel
{
	Q_OBJECT
public:
	using KFilePlacesModel::KFilePlacesModel;
	QVariant data(const QModelIndex &index, int role) const override;
	/** The mounted disk in this folder, as udisks names it, if it can be taken out and this folder is its first one. */
	QString removable(const QUrl &folder) const;
	/** Whether a whole Linux system is on this disk. It may not start any more once its top folder has another owner. */
	static bool hasSystem(const QString &disk);
	/** Puts a network folder into the list, unless it is there already. */
	void keep(const QString &name, const QUrl &folder);
	/** What went wrong with a disk, without the words of the tools that said it. */
	static QString plain(const QString &message);
};

class Places : public KFilePlacesView
{
	Q_OBJECT
public:
	explicit Places(KFilePlacesModel *model, QWidget *parent = nullptr);

Q_SIGNALS:
	/** A disk is about to be taken out, so nothing may stay open there. */
	void leaving(const QUrl &url, const QString &name);

protected:
	void changeEvent(QEvent *event) override;

private:
	void color();
};
