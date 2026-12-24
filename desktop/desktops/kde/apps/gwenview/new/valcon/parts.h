/*
    SPDX-FileCopyrightText: 2026 The Valcon authors

    SPDX-License-Identifier: GPL-2.0-or-later
*/
#pragma once

#include <KMessageWidget>

#include <QPalette>

class QPainter;

namespace Gwenview
{
/** What lies behind a small picture that is selected or under the pointer. The accent color is the theme's, also in a window that is not in use. */
void drawPlate(QPainter *painter, const QRect &rect, const QPalette &palette, bool selected, bool underMouse, bool focus);

/** A small picture with round corners. One that is see-through keeps its own shape. */
void drawPicture(QPainter *painter, const QRect &rect, const QPixmap &pixmap, const QPalette &palette);

/** KDE's message, as one of Valcon's cards. */
class Message : public KMessageWidget
{
    Q_OBJECT
public:
    explicit Message(QWidget *parent = nullptr);

protected:
    void paintEvent(QPaintEvent *event) override;
};

} // namespace
