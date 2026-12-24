/*
    SPDX-FileCopyrightText: 2026 The Valcon authors

    SPDX-License-Identifier: GPL-2.0-or-later
*/
#pragma once

#include <QWidget>

namespace Gwenview
{
/** The large card at the top of the first page. */
class StartHero : public QWidget
{
    Q_OBJECT
public:
    explicit StartHero(QWidget *parent = nullptr);

Q_SIGNALS:
    void openRequested();
    void picturesRequested();

protected:
    void paintEvent(QPaintEvent *event) override;
};

} // namespace
