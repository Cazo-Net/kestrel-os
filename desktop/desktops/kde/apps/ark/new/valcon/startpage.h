/*
    SPDX-FileCopyrightText: 2026 The Valcon authors

    SPDX-License-Identifier: GPL-2.0-or-later
*/
#pragma once

#include <QScrollArea>

class MainWindow;
class QLabel;
class QListView;
class QModelIndex;
class QPushButton;
class RecentFilesModel;

/** The first page: make or open an archive, and the archives that were open before. */
class StartPage : public QScrollArea
{
    Q_OBJECT

public:
    explicit StartPage(MainWindow *mainWindow, QWidget *parent = nullptr);

protected:
    bool eventFilter(QObject *object, QEvent *event) override;

private:
    void open(const QModelIndex &index);
    void showMenu(const QPoint &pos);
    void updateRecent();

    MainWindow *const m_mainWindow;
    RecentFilesModel *const m_model;
    QListView *m_recent;
    QLabel *m_none;
    QPushButton *m_clear;
};
