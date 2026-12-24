/*
    SPDX-FileCopyrightText: 2026 The Valcon authors

    SPDX-License-Identifier: GPL-2.0-or-later
*/

#include "starthero.h"

#include "look.h"
#include "shape.h"

#include <KAboutData>
#include <KLocalizedString>

#include <QApplication>
#include <QBoxLayout>
#include <QIcon>
#include <QPainter>
#include <QPushButton>

namespace Gwenview
{
static const int HEIGHT = 184;

StartHero::StartHero(QWidget *parent)
    : QWidget(parent)
{
    setFixedHeight(HEIGHT);
    auto open = new QPushButton(QIcon::fromTheme(QStringLiteral("document-open")), i18nc("@action:button", "Open Image…"));
    open->setDefault(true);
    connect(open, &QPushButton::clicked, this, &StartHero::openRequested);
    auto pictures = new QPushButton(QIcon::fromTheme(QStringLiteral("folder-pictures")), i18nc("@action:button", "Browse Pictures"));
    connect(pictures, &QPushButton::clicked, this, &StartHero::picturesRequested);

    auto buttons = Look::row(10);
    buttons->addWidget(open);
    buttons->addWidget(pictures);
    buttons->addStretch(1);
    auto column = Look::column(0);
    column->setContentsMargins(32, 12, 12, 26);
    column->addStretch(1);
    column->addLayout(buttons);
    setLayout(column);
}

void StartHero::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    const QRectF box(rect());
    Look::card(&p, box, 18, 32);
    p.save();
    p.setRenderHint(QPainter::Antialiasing);
    p.setClipPath(::Shape::outline(box.adjusted(1, 1, -1, -1), 17, 32));
    if (const QPixmap light = Look::light(QStringLiteral("stage"), height(), devicePixelRatioF()); !light.isNull()) {
        p.setOpacity(.3 + .7 * std::clamp((width() - 520) / 260., 0., 1.)); // in a narrow window the words stand on the picture
        p.drawPixmap(QPointF(box.right() - light.deviceIndependentSize().width(), 0), light);
    }
    p.restore();
    const int wide = std::min(460, width() - 80);
    QFont large = Look::font(Look::Title);
    large.setPointSizeF(QApplication::font().pointSizeF() * 2.1);
    p.setFont(large);
    p.setPen(Look::over(1));
    const int line = QFontMetrics(large).height();
    p.drawText(QRect(32, 22, wide, line), Qt::AlignLeft | Qt::AlignVCenter | Qt::TextSingleLine, KAboutData::applicationData().displayName());
    p.setFont(QApplication::font());
    p.setPen(Look::over(.6));
    p.drawText(QRect(32, 26 + line, wide, 48), Qt::AlignLeft | Qt::AlignTop | Qt::TextWordWrap, i18n("Look through your pictures and films, and turn, crop or improve them."));
}

} // namespace

#include "moc_starthero.cpp"
