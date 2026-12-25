// A lit card of Valcon for this program's windows, with one of the desktop's pictures of light if wanted.
// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once

#include <QColor>
#include <QQmlEngine>
#include <QQuickPaintedItem>

class LitCard : public QQuickPaintedItem
{
    Q_OBJECT
    QML_ELEMENT
    Q_PROPERTY(qreal radius MEMBER m_radius NOTIFY changed)
    /** How much of the lower right corner was cut off before Plume. It changes nothing any more. */
    Q_PROPERTY(qreal cut MEMBER m_cut NOTIFY changed)
    /** Brighter by this much, as under the pointer */
    Q_PROPERTY(qreal lift MEMBER m_lift NOTIFY changed)
    /** How much of the accent color is in it */
    Q_PROPERTY(qreal warm MEMBER m_warm NOTIFY changed)
    Q_PROPERTY(bool framed MEMBER m_framed NOTIFY changed)
    /** The theme's accent, also while the window is not the active one */
    Q_PROPERTY(QColor accent READ accent NOTIFY changed)
    Q_PROPERTY(QString picture MEMBER m_picture NOTIFY changed)
public:
    explicit LitCard(QQuickItem *parent = nullptr);
    void paint(QPainter *painter) override;
    QColor accent() const;

Q_SIGNALS:
    void changed();

protected:
    void itemChange(ItemChange change, const ItemChangeData &value) override;
    bool eventFilter(QObject *watched, QEvent *event) override;

private:
    qreal m_radius = 14, m_cut = 22, m_lift = 0, m_warm = 0;
    bool m_framed = false;
    QString m_picture;
};
