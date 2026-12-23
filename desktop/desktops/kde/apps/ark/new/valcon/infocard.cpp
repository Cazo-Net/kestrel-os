/*
    SPDX-FileCopyrightText: 2026 The Valcon authors

    SPDX-License-Identifier: GPL-2.0-or-later
*/

#include "infocard.h"

#include "archiveentry.h"
#include "archivemodel.h"
#include "look.h"

#include <KIO/Global>
#include <KLocalizedString>

#include <QBoxLayout>
#include <QFileInfo>
#include <QGridLayout>
#include <QIcon>
#include <QLocale>
#include <QMimeDatabase>

using namespace Kerfuffle;

static const int ICON = 80;

InfoCard::InfoCard(ArchiveModel *model, QWidget *parent)
    : QScrollArea(parent)
    , m_model(model)
    , m_icon(new QLabel)
    , m_name(Look::label({}, Look::Heading))
    , m_facts(new QGridLayout)
{
    setObjectName(QStringLiteral("infocard"));
    setFrameShape(NoFrame);
    setWidgetResizable(true);
    setHorizontalScrollBarPolicy(Qt::ScrollBarAlwaysOff);
    setMinimumWidth(200);
    viewport()->setAutoFillBackground(false);

    m_icon->setAlignment(Qt::AlignCenter);
    m_name->setWordWrap(true);
    m_name->setTextInteractionFlags(Qt::TextSelectableByMouse);
    m_facts->setContentsMargins(0, 0, 0, 0);
    m_facts->setHorizontalSpacing(12);
    m_facts->setVerticalSpacing(7);
    m_facts->setColumnStretch(1, 1);

    auto *inside = Look::column(12);
    inside->setContentsMargins(16, 20, 16, 24);
    inside->addWidget(m_icon);
    inside->addWidget(m_name);
    inside->addLayout(m_facts);
    auto *card = new Card;
    card->setLayout(inside);
    auto *page = new QWidget;
    auto *column = Look::column(0);
    column->setContentsMargins(12, 12, 12, 12);
    column->addWidget(card);
    column->addStretch(1);
    page->setLayout(column);
    setWidget(page);
    page->setAutoFillBackground(false);

    updateWithDefaults();
}

QSize InfoCard::sizeHint() const
{
    return {264, 300};
}

/** Text with places where a line may end, because names seldom have blanks. */
static QString breakable(const QString &text)
{
    QString result;
    int since = 0;
    for (const QChar c : Look::shown(text)) {
        result += c;
        since = c.isSpace() ? 0 : since + 1;
        if (!c.isLowSurrogate() && !c.isHighSurrogate() && ((since > 8 && !c.isLetterOrNumber()) || since > 22)) {
            result += QChar(0x200b);
            since = 0;
        }
    }
    return result;
}

void InfoCard::start(const QString &icon, const QString &name)
{
    m_icon->setPixmap(QIcon::fromTheme(icon, QIcon::fromTheme(QStringLiteral("application-octet-stream"))).pixmap(QSize(ICON, ICON), devicePixelRatioF()));
    m_name->setText(breakable(name));
    while (QLayoutItem *item = m_facts->takeAt(0)) {
        delete item->widget();
        delete item;
    }
}

void InfoCard::add(const QString &name, const QString &value)
{
    if (value.isEmpty())
        return;
    const int row = m_facts->rowCount();
    auto *n = Look::label(name, Look::Note), *v = Look::label(breakable(value));
    n->setWordWrap(false);
    n->setContentsMargins(0, 2, 0, 0); // its letters are smaller, and stand on the same line this way
    v->setWordWrap(true);
    v->setTextInteractionFlags(Qt::TextSelectableByMouse);
    m_facts->addWidget(n, row, 0, Qt::AlignTop);
    m_facts->addWidget(v, row, 1);
}

static QString count(quint64 folders, quint64 files)
{
    QStringList parts;
    if (folders)
        parts += i18np("1 folder", "%1 folders", folders);
    if (files || !folders)
        parts += i18np("1 file", "%1 files", files);
    return parts.join(QStringLiteral(", "));
}

void InfoCard::updateWithDefaults()
{
    const QString name = prettyFileName();
    if (name.isEmpty()) {
        start(QStringLiteral("application-x-archive"), i18n("No archive loaded"));
        return;
    }
    const QMimeType type = QMimeDatabase().mimeTypeForFile(name, QMimeDatabase::MatchExtension);
    start(type.isDefault() ? QStringLiteral("application-x-archive") : type.iconName(), name);
    Archive *archive = m_model->archive();
    if (!archive)
        return;
    add(i18n("Kind"), archive->mimeType().comment());
    add(i18n("Holds"), count(m_model->numberOfFolders(), m_model->numberOfFiles()));
    if (const qint64 packed = QFileInfo(archive->fileName()).size())
        add(i18n("Packed"), Look::size(packed));
    if (m_model->uncompressedSize())
        add(i18n("Unpacked"), Look::size(m_model->uncompressedSize()));
    if (archive->encryptionType() != Archive::Unencrypted)
        add(i18n("Password"), i18n("Protected"));
    if (archive->isReadOnly())
        add(i18n("You can"), i18n("look into it and extract"));
}

QString InfoCard::prettyFileName() const
{
    if (m_prettyFileName.isEmpty() && m_model->archive())
        return QFileInfo(m_model->archive()->fileName()).fileName();
    return m_prettyFileName;
}

void InfoCard::setPrettyFileName(const QString &fileName)
{
    m_prettyFileName = fileName;
}

void InfoCard::setIndex(const QModelIndex &index)
{
    if (!index.isValid()) {
        updateWithDefaults();
        return;
    }
    const Archive::Entry *entry = m_model->entryForIndex(index);
    if (!entry)
        return;

    QMimeDatabase db;
    const QMimeType type = entry->isDir() ? db.mimeTypeForName(QStringLiteral("inode/directory"))
                                          : db.mimeTypeForFile(entry->displayName(), QMimeDatabase::MatchExtension);
    start(type.iconName(), entry->displayName());
    add(i18n("Kind"),
        entry->isExecutable() && type.isDefault() ? db.mimeTypeForName(QStringLiteral("application/x-executable")).comment() : type.comment());
    const quint64 size = entry->property("size").toULongLong();
    const QString link = entry->property("link").toString();
    if (entry->isDir()) {
        uint folders = 0, files = 0;
        entry->countChildren(folders, files);
        add(i18n("Holds"), count(folders, files));
        if (size)
            add(i18n("Size"), Look::size(size));
    } else if (link.isEmpty()) {
        add(i18n("Size"), size ? Look::size(size) : i18n("Unknown size"));
        if (const quint64 packed = entry->property("compressedSize").toULongLong())
            add(i18n("Packed"), Look::size(packed));
    }
    add(i18n("Target"), link);
    if (const QDateTime changed = entry->property("timestamp").toDateTime(); changed.isValid())
        add(i18n("Changed"), Look::moment(changed));
    add(i18n("Owner"), entry->property("owner").toString());
    add(i18n("Group"), entry->property("group").toString());
    if (entry->property("isPasswordProtected").toBool())
        add(i18n("Password"), i18n("Protected"));
}

void InfoCard::setIndexes(const QModelIndexList &list)
{
    if (list.isEmpty()) {
        updateWithDefaults();
    } else if (list.size() == 1) {
        setIndex(list[0]);
    } else {
        start(QStringLiteral("application-x-archive"), i18np("One file selected", "%1 files selected", list.size()));
        quint64 size = 0;
        for (const QModelIndex &index : list)
            size += m_model->entryForIndex(index)->property("size").toULongLong();
        add(i18n("Size"), Look::size(size));
    }
}
