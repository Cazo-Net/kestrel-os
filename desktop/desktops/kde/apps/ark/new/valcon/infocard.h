/*
    SPDX-FileCopyrightText: 2026 The Valcon authors

    SPDX-License-Identifier: GPL-2.0-or-later
*/
#pragma once

#include <QModelIndexList>
#include <QScrollArea>

class ArchiveModel;
class QGridLayout;
class QLabel;

/** What is known about the archive, or about what is chosen in it. */
class InfoCard : public QScrollArea
{
    Q_OBJECT

public:
    explicit InfoCard(ArchiveModel *model, QWidget *parent = nullptr);

    void setIndex(const QModelIndex &index);
    void setIndexes(const QModelIndexList &list);

    /** The name of the open archive, unless another one was set. */
    QString prettyFileName() const;
    /** Of use when an archive from another computer was copied here under another name. */
    void setPrettyFileName(const QString &fileName);
    void updateWithDefaults();

    QSize sizeHint() const override;

private:
    void start(const QString &icon, const QString &name);
    void add(const QString &name, const QString &value);

    ArchiveModel *const m_model;
    QString m_prettyFileName;
    QLabel *m_icon, *m_name;
    QGridLayout *m_facts;
};
