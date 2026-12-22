/* The list of places on the left: the user's folders, disks and servers. */
#pragma once
#include <KFilePlacesView>

class KFilePlacesModel;

class Places : public KFilePlacesView
{
	Q_OBJECT
public:
	explicit Places(KFilePlacesModel *model, QWidget *parent = nullptr);

Q_SIGNALS:
	/** A disk is about to be taken out, so nothing may stay open there. */
	void leaving(const QUrl &url);

protected:
	void changeEvent(QEvent *event) override;

private:
	void color();
};
