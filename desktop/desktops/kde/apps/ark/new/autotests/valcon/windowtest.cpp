// Valcon's window of the archive manager: the first page, the list, the panel, and every command of an open archive.
// SPDX-License-Identifier: GPL-2.0-or-later
#include "mainwindow.h"
#include "startpage.h"

#include <KActionCollection>
#include <KConfigGroup>
#include <KLocalizedString>
#include <KParts/ReadWritePart>
#include <KRecentFilesMenu>
#include <KSharedConfig>
#include <KXMLGUIFactory>

#include <QClipboard>
#include <QDialog>
#include <QDialogButtonBox>
#include <QEventLoop>
#include <QLabel>
#include <QLineEdit>
#include <QListView>
#include <QMenu>
#include <QMimeData>
#include <QPlainTextEdit>
#include <QPointer>
#include <QPushButton>
#include <QTemporaryDir>
#include <QTest>
#include <QTimer>
#include <QToolButton>
#include <QTreeView>

// QTest's own waiting deletes objects before it handles the events that were sent earlier. The program never does
// that, and its jobs, which end in a thread of their own, would be gone while their last signals are on the way.
#define WAIT_FOR(what) \
    for (int i = 0; i < 200 && !(what); ++i) { \
        QEventLoop loop; \
        QTimer::singleShot(50, &loop, &QEventLoop::quit); \
        loop.exec(); \
    } \
    QVERIFY(what)

class WindowTest : public QObject
{
    Q_OBJECT

    QTemporaryDir m_dir;
    MainWindow *m_window = nullptr;
    KParts::ReadWritePart *m_part = nullptr;
    QTreeView *m_view = nullptr;

    QAction *action(const char *name)
    {
        QAction *found = m_part->actionCollection()->action(QLatin1String(name));
        return found ? found : m_window->actionCollection()->action(QLatin1String(name));
    }
    QString path(const QString &name)
    {
        return m_dir.filePath(name);
    }
    QByteArray content(const QString &name)
    {
        QFile file(path(name));
        return file.open(QIODevice::ReadOnly) ? file.readAll() : QByteArray();
    }
    QStringList names(const QModelIndex &parent = {})
    {
        QStringList result;
        for (int i = 0; i < m_view->model()->rowCount(parent); ++i)
            result += m_view->model()->index(i, 0, parent).data().toString();
        return result;
    }
    QModelIndex find(const QString &name, const QModelIndex &parent = {})
    {
        return m_view->model()->index(names(parent).indexOf(name), 0, parent);
    }
    void choose(const QModelIndex &index)
    {
        QVERIFY(index.isValid());
        m_view->selectionModel()->setCurrentIndex(index, QItemSelectionModel::ClearAndSelect | QItemSelectionModel::Rows);
    }
    void open(const QString &name)
    {
        m_window->openUrl(QUrl::fromLocalFile(path(name)));
        WAIT_FOR(m_view->isEnabled());
        WAIT_FOR(m_view->model()->rowCount() > 0);
    }
    /** All the words that the panel shows. */
    QString panel()
    {
        QStringList words;
        const auto labels = m_window->findChild<QScrollArea *>(QStringLiteral("infocard"))->findChildren<QLabel *>();
        for (const QLabel *label : labels)
            if (!label->text().isEmpty())
                words += label->text().remove(QChar(0x200b));
        return words.join(QLatin1Char('|'));
    }
    /** Do something with the next question that comes up. */
    void answer(std::function<void(QDialog *)> what)
    {
        auto *timer = new QTimer(this);
        connect(timer, &QTimer::timeout, this, [timer, what] {
            if (auto *dialog = qobject_cast<QDialog *>(QApplication::activeModalWidget())) {
                timer->deleteLater();
                timer->stop();
                what(dialog);
            }
        });
        timer->start(50);
    }

private Q_SLOTS:
    void initTestCase()
    {
        QCoreApplication::setApplicationName(QStringLiteral("ark"));
        QStandardPaths::setTestModeEnabled(true);
        KSharedConfig::openConfig()->deleteGroup(QStringLiteral("General"));
        KLocalizedString::setApplicationDomain(QByteArrayLiteral("ark"));
        QVERIFY(QDir().mkpath(path(QStringLiteral("plugins/kf6/parts"))));
        QVERIFY(QFile::link(QStringLiteral(PART), path(QStringLiteral("plugins/kf6/parts/arkpart.so"))));
        QCoreApplication::addLibraryPath(path(QStringLiteral("plugins")));
        for (const char *name : {"test.zip", "archivetest_encrypted.zip", "simplearchive.tar.gz"})
            QVERIFY(QFile::copy(QStringLiteral(DATA) + QLatin1String(name), path(QLatin1String(name))));
        QVERIFY(QDir().mkpath(path(QStringLiteral("out"))));
        KConfigGroup(KSharedConfig::openConfig(), QStringLiteral("ExtractDialog")).writePathEntry("DirHistory", QStringList{path(QStringLiteral("out"))});

        m_window = new MainWindow;
        QVERIFY(m_window->loadPart());
        m_window->recentFilesMenu()->clearRecentFiles();
        m_window->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_window));
        const auto clients = m_window->guiFactory()->clients();
        for (KXMLGUIClient *client : clients)
            if (auto *part = dynamic_cast<KParts::ReadWritePart *>(client))
                m_part = part;
        QVERIFY(m_part);
        m_view = m_part->widget()->findChild<QTreeView *>();
        QVERIFY(m_view);
    }
    void cleanupTestCase()
    {
        const QPointer<MainWindow> window = m_window;
        QVERIFY(m_window->close()); // it deletes itself
        WAIT_FOR(!window);
    }

    void firstPage()
    {
        auto *page = m_window->findChild<StartPage *>();
        QVERIFY(page->isVisible());
        auto *list = page->findChild<QListView *>();
        QCOMPARE(list->model()->rowCount(), 0);
        // both commands ask what to open or make
        const auto buttons = page->findChildren<QPushButton *>();
        int asked = 0;
        for (QPushButton *button : buttons) {
            if (button->text().startsWith(QLatin1String("New Archive"))) {
                answer([&asked](QDialog *dialog) {
                    ++asked;
                    dialog->reject();
                });
                button->click();
            }
        }
        QCOMPARE(asked, 1);
        open(QStringLiteral("simplearchive.tar.gz"));
        QVERIFY(!page->isVisible());
        QVERIFY(m_view->isVisible());
        QVERIFY(m_view->hasFocus() || !m_window->isActiveWindow());
        // it is in the list now, and a click there opens it
        action("help_welcome_page")->trigger();
        QVERIFY(page->isVisible());
        QCOMPARE(list->model()->rowCount(), 1);
        QCOMPARE(list->model()->index(0, 0).data().toString(), QStringLiteral("simplearchive.tar.gz"));
        QTest::mouseClick(list->viewport(), Qt::LeftButton, {}, list->visualRect(list->model()->index(0, 0)).center());
        WAIT_FOR(!page->isVisible());
        WAIT_FOR(m_view->isEnabled());
        // the way to close the page
        action("help_welcome_page")->trigger();
        page->findChild<QToolButton *>()->click();
        QVERIFY(!page->isVisible());
        // forget them all
        for (QPushButton *button : buttons)
            if (button->text() == QLatin1String("Clear List"))
                button->click();
        QCOMPARE(list->model()->rowCount(), 0);
    }
    void listAndPanel()
    {
        open(QStringLiteral("test.zip"));
        QCOMPARE(names(), (QStringList{QStringLiteral("dir1"), QStringLiteral("dir2"), QStringLiteral("empty_dir"), QStringLiteral("a.txt"), QStringLiteral("b.txt")}));
        qInfo() << panel();
        QVERIFY(panel().startsWith(QLatin1String("test.zip|Kind|Zip archive|Holds|")));
        choose(find(QStringLiteral("a.txt")));
        qInfo() << panel();
        QVERIFY(panel().startsWith(QLatin1String("a.txt|Kind|")));
        choose(find(QStringLiteral("dir1")));
        QVERIFY(panel().contains(QLatin1String("1 folder, 2 files")));
        m_view->selectAll();
        QVERIFY(panel().startsWith(QLatin1String("5 files selected|Size|")));
        m_view->clearSelection();
        QVERIFY(panel().startsWith(QLatin1String("test.zip|")));
        QVERIFY(action("show-infopanel")->isChecked());
        auto *card = m_window->findChild<QScrollArea *>(QStringLiteral("infocard"));
        action("show-infopanel")->trigger();
        QVERIFY(!card->isVisible());
        action("show-infopanel")->trigger();
        QVERIFY(card->isVisible());
    }
    void search()
    {
        action("edit_find")->trigger();
        QLineEdit *field = nullptr;
        const auto fields = m_part->widget()->findChildren<QLineEdit *>();
        for (QLineEdit *f : fields)
            if (!f->placeholderText().isEmpty())
                field = f;
        QVERIFY(field && field->isVisible());
        field->setText(QStringLiteral("dir2"));
        WAIT_FOR(names() == (QStringList{QStringLiteral("dir2")}));
        QTest::keyClick(field, Qt::Key_Escape);
        WAIT_FOR(names().size() == (5));
    }
    void rename()
    {
        open(QStringLiteral("test.zip"));
        choose(find(QStringLiteral("a.txt")));
        QVERIFY(action("renamefile")->isEnabled());
        action("renamefile")->trigger();
        auto *editor = m_view->viewport()->findChild<QLineEdit *>();
        QVERIFY(editor);
        QCOMPARE(editor->text(), QStringLiteral("a.txt"));
        editor->setText(QStringLiteral("first.txt"));
        QTest::keyClick(editor, Qt::Key_Return);
        WAIT_FOR(names().contains(QStringLiteral("first.txt")));
        QVERIFY(!names().contains(QStringLiteral("a.txt")));
        WAIT_FOR(m_view->isEnabled());
    }
    void add()
    {
        QFile file(path(QStringLiteral("new.txt")));
        QVERIFY(file.open(QIODevice::WriteOnly));
        file.write("something new");
        file.close();
        QMimeData data;
        data.setUrls({QUrl::fromLocalFile(file.fileName())});
        QVERIFY(m_view->model()->dropMimeData(&data, Qt::CopyAction, -1, -1, {}));
        WAIT_FOR(names().contains(QStringLiteral("new.txt")));
        WAIT_FOR(m_view->isEnabled());
        m_view->clearSelection();
        QVERIFY(panel().startsWith(QLatin1String("test.zip|")));
    }
    void copyAndCut()
    {
        choose(find(QStringLiteral("new.txt")));
        action("edit_copy")->trigger();
        choose(find(QStringLiteral("dir2")));
        action("edit_paste")->trigger();
        WAIT_FOR(names(find(QStringLiteral("dir2"))).contains(QStringLiteral("new.txt")));
        WAIT_FOR(m_view->isEnabled());
        choose(find(QStringLiteral("first.txt")));
        action("edit_cut")->trigger();
        choose(find(QStringLiteral("dir2")));
        action("edit_paste")->trigger();
        WAIT_FOR(names(find(QStringLiteral("dir2"))).contains(QStringLiteral("first.txt")));
        QVERIFY(!names().contains(QStringLiteral("first.txt")));
        WAIT_FOR(m_view->isEnabled());
    }
    void remove()
    {
        choose(find(QStringLiteral("b.txt")));
        answer([](QDialog *dialog) {
            dialog->findChild<QDialogButtonBox *>()->button(QDialogButtonBox::Yes)->click();
        });
        action("deletefile")->trigger();
        WAIT_FOR(!names().contains(QStringLiteral("b.txt")));
        WAIT_FOR(m_view->isEnabled());
    }
    void extract()
    {
        m_view->clearSelection();
        QMenu *menu = action("extract")->menu();
        QVERIFY(menu);
        Q_EMIT menu->aboutToShow();
        QAction *quick = menu->actions().constLast();
        QCOMPARE(quick->text(), path(QStringLiteral("out")));
        quick->trigger();
        WAIT_FOR(content(QStringLiteral("out/test/new.txt")) == (QByteArray("something new")));
        WAIT_FOR(content(QStringLiteral("out/test/dir2/new.txt")) == (QByteArray("something new")));
        QVERIFY(QFile::exists(path(QStringLiteral("out/test/dir2/first.txt"))));
        QVERIFY(!QFile::exists(path(QStringLiteral("out/test/b.txt"))));
        WAIT_FOR(m_view->isEnabled());
    }
    void questions()
    {
        // every window that the commands open comes up and closes again
        for (const char *name : {"extract", "extract_all", "properties", "add"}) {
            bool came = false;
            QVERIFY2(action(name)->isEnabled(), name);
            answer([&came](QDialog *dialog) {
                came = true;
                dialog->reject();
            });
            action(name)->trigger();
            WAIT_FOR(came);
        }
    }
    void testing()
    {
        QString text;
        answer([&text](QDialog *dialog) {
            const auto labels = dialog->findChildren<QLabel *>();
            for (const QLabel *label : labels)
                text += label->text();
            dialog->accept();
        });
        action("test_archive")->trigger();
        WAIT_FOR(!text.isEmpty());
        QVERIFY2(text.contains(QLatin1String("passed")), qPrintable(text));
        WAIT_FOR(m_view->isEnabled());
    }
    void comment()
    {
        auto *field = m_part->widget()->findChild<QPlainTextEdit *>();
        QVERIFY(!field->isVisible());
        QVERIFY(action("edit_comment")->isEnabled());
        action("edit_comment")->trigger();
        QVERIFY(field->isVisible());
        field->setPlainText(QStringLiteral("For the report"));
        QToolButton *save = nullptr;
        const auto buttons = m_part->widget()->findChildren<QToolButton *>();
        for (QToolButton *button : buttons)
            if (button->text() == QLatin1String("Save") && button->isVisible())
                save = button;
        QVERIFY(save);
        save->click();
        WAIT_FOR(m_view->isEnabled());
        open(QStringLiteral("simplearchive.tar.gz"));
        QVERIFY(!field->isVisible());
        open(QStringLiteral("test.zip"));
        QVERIFY(field->isVisible());
        QCOMPARE(field->toPlainText(), QStringLiteral("For the report"));
    }
    void password()
    {
        open(QStringLiteral("archivetest_encrypted.zip"));
        QCOMPARE(names(), QStringList{QStringLiteral("foo.txt")});
        QVERIFY(panel().contains(QLatin1String("Password|Protected")));
        QVERIFY(!action("add")->isEnabled());
    }
};

QTEST_MAIN(WindowTest)
#include "windowtest.moc"
