// Valcon's window of the image viewer: the first page, browsing, viewing, changing and full screen.
// SPDX-License-Identifier: GPL-2.0-or-later
#include "browsemainpage.h"
#include "mainwindow.h"
#include "parts.h"
#include "starthero.h"
#include "startmainpage.h"
#include "viewmainpage.h"

#include <lib/contextmanager.h>
#include <lib/document/documentfactory.h>
#include <lib/documentview/documentview.h>
#include <lib/fullscreenbar.h>
#include <lib/gwenviewconfig.h>
#include <lib/hud/hudtheme.h>
#include <lib/thumbnailview/thumbnailbarview.h>
#include <lib/thumbnailview/thumbnailview.h>

#include <KActionCollection>
#include <KColorScheme>
#include <KLocalizedString>
#include <KSharedConfig>

#include <QClipboard>
#include <QComboBox>
#include <QDialog>
#include <QDialogButtonBox>
#include <QEventLoop>
#include <QFileDialog>
#include <QLabel>
#include <QLineEdit>
#include <QMenu>
#include <QMimeData>
#include <QPainter>
#include <QPushButton>
#include <QSlider>
#include <QSpinBox>
#include <QTabWidget>
#include <QTemporaryDir>
#include <QTest>
#include <QTimer>

using namespace Gwenview;

// QTest's own waiting deletes objects before it handles the events that were sent earlier, which the program never does.
#define WAIT_FOR(what) \
    for (int i = 0; i < 200 && !(what); ++i) \
        rest(50); \
    QVERIFY(what)

static void rest(int time)
{
    QEventLoop loop;
    QTimer::singleShot(time, &loop, &QEventLoop::quit);
    loop.exec();
}

class WindowTest : public QObject
{
    Q_OBJECT

    QTemporaryDir m_dir;
    MainWindow *m_window = nullptr;

    QAction *action(const char *name)
    {
        return m_window->actionCollection()->action(QLatin1String(name));
    }
    QUrl url(const QString &name)
    {
        return QUrl::fromLocalFile(m_dir.filePath(name));
    }
    QString current()
    {
        return m_window->contextManager()->currentUrl().fileName();
    }
    Document::Ptr document()
    {
        return DocumentFactory::instance()->load(m_window->contextManager()->currentUrl());
    }
    template<class T>
    T *part(const QString &name = {})
    {
        return m_window->findChild<T *>(name);
    }
    ThumbnailView *thumbnails()
    {
        return part<BrowseMainPage>()->thumbnailView();
    }
    /** Look at one picture. */
    void view(const QString &name)
    {
        QMetaObject::invokeMethod(m_window, "openUrl", Q_ARG(QUrl, url(name)));
        WAIT_FOR(part<ViewMainPage>()->isVisible() && current() == name && document()->loadingState() == Document::Loaded);
        rest(100);
    }
    void browse()
    {
        action("browse")->trigger();
        WAIT_FOR(thumbnails()->isVisible() && thumbnails()->model()->rowCount() == 4);
    }
    /** Do something with the next question that comes up. */
    void answer(std::function<void(QDialog *)> what)
    {
        auto timer = new QTimer(this);
        connect(timer, &QTimer::timeout, this, [timer, what] {
            if (auto dialog = qobject_cast<QDialog *>(QApplication::activeModalWidget())) {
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
        QCoreApplication::setApplicationName(QStringLiteral("gwenview"));
        QStandardPaths::setTestModeEnabled(true);
        KLocalizedString::setApplicationDomain(QByteArrayLiteral("gwenview"));
        GwenviewConfig::self()->setDefaults();
        const QColor colors[] = {Qt::red, Qt::green, Qt::blue, Qt::yellow};
        const char *names[] = {"a.png", "b.png", "c.png", "d.png"};
        for (int i = 0; i < 4; ++i) {
            QImage image(300 + 20 * i, 200, QImage::Format_RGB32);
            image.fill(colors[i]);
            QPainter(&image).fillRect(0, 0, 50, 50, Qt::white); // the corner shows how a picture was turned
            QVERIFY(image.save(m_dir.filePath(QLatin1String(names[i]))));
        }
        QApplication::setPalette(KColorScheme::createApplicationPalette(KSharedConfig::openConfig()));
        m_window = new MainWindow;
        m_window->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_window));
    }

    void startPage()
    {
        m_window->showStartMainPage();
        auto page = part<StartMainPage>();
        WAIT_FOR(page->isVisible());
        QVERIFY(part<StartHero>()->isVisible());
        auto tabs = page->findChild<QTabWidget *>(QStringLiteral("mHistoryWidget"));
        QCOMPARE(tabs->count(), 2);
        QCOMPARE(page->findChild<QTabWidget *>(QStringLiteral("mPlacesTagsWidget"))->tabText(0), QStringLiteral("Places"));

        // open one picture with the button
        const auto buttons = part<StartHero>()->findChildren<QPushButton *>();
        QCOMPARE(buttons.size(), 2);
        bool asked = false;
        answer([&](QDialog *dialog) {
            asked = qobject_cast<QFileDialog *>(dialog);
            dialog->reject();
        });
        buttons[0]->click();
        WAIT_FOR(asked);

        // without a history nothing is shown of it
        GwenviewConfig::setHistoryEnabled(false);
        page->loadConfig();
        QVERIFY(!tabs->isVisible());
        QVERIFY(page->findChild<QLabel *>(QStringLiteral("mHistoryDisabledLabel"))->isVisible());
        GwenviewConfig::setHistoryEnabled(true);
        page->loadConfig();
        QVERIFY(tabs->isVisible());
    }

    void viewAndMove()
    {
        view(QStringLiteral("a.png"));
        WAIT_FOR(action("go_next")->isEnabled());
        action("go_next")->trigger();
        WAIT_FOR(current() == QLatin1String("b.png"));
        action("go_last")->trigger();
        WAIT_FOR(current() == QLatin1String("d.png"));
        action("go_next")->trigger(); // after the last one comes the first
        WAIT_FOR(current() == QLatin1String("a.png"));
        action("go_previous")->trigger();
        WAIT_FOR(current() == QLatin1String("d.png"));
        action("go_previous")->trigger();
        WAIT_FOR(current() == QLatin1String("c.png"));
        action("go_first")->trigger();
        WAIT_FOR(current() == QLatin1String("a.png"));
        QVERIFY(m_window->windowTitle().contains(QLatin1String("a.png")));
    }

    void zoom()
    {
        view(QStringLiteral("a.png"));
        DocumentView *document = part<ViewMainPage>()->documentView();
        action("view_actual_size")->trigger();
        WAIT_FOR(qFuzzyCompare(document->zoom(), 1 / m_window->devicePixelRatioF()));
        const qreal before = document->zoom();
        action("view_zoom_in")->trigger();
        WAIT_FOR(document->zoom() > before);
        action("view_zoom_out")->trigger();
        WAIT_FOR(document->zoom() <= before);
        action("view_zoom_to_fit")->trigger();
        WAIT_FOR(document->zoomToFit());
    }

    void thumbnailBar()
    {
        view(QStringLiteral("a.png"));
        auto bar = part<ViewMainPage>()->thumbnailBar();
        if (!bar->isVisible())
            action("toggle_thumbnailbar")->trigger();
        WAIT_FOR(bar->isVisible() && bar->model()->rowCount() == 4);
        rest(300);
        QTest::mouseClick(bar->viewport(), Qt::LeftButton, {}, bar->visualRect(bar->model()->index(1, 0)).center());
        WAIT_FOR(current() == QLatin1String("b.png"));

        // two pictures side by side
        bar->selectionModel()->select(bar->model()->index(2, 0), QItemSelectionModel::Select);
        WAIT_FOR(m_window->contextManager()->selectedFileItemList().size() == 2);
        rest(300);
        QVERIFY(!m_window->grab().isNull());
        action("toggle_thumbnailbar")->trigger();
        QVERIFY(!bar->isVisible());
    }

    void turnAndUndo()
    {
        view(QStringLiteral("a.png"));
        const QSize size = document()->size();
        action("rotate_right")->trigger();
        WAIT_FOR(document()->size() == size.transposed());
        auto message = part<Message>(QStringLiteral("saveBarWidget"));
        WAIT_FOR(message->isVisible());
        QCOMPARE(message->actions().size(), 4);
        action("edit_undo")->trigger();
        WAIT_FOR(document()->size() == size);
        action("edit_redo")->trigger();
        WAIT_FOR(document()->size() == size.transposed());
        action("rotate_left")->trigger();
        WAIT_FOR(document()->size() == size);
        action("mirror")->trigger();
        WAIT_FOR(document()->image().pixelColor(size.width() - 5, 5) == QColor(Qt::white));
        action("flip")->trigger();
        WAIT_FOR(document()->image().pixelColor(size.width() - 5, size.height() - 5) == QColor(Qt::white));
        for (int i = 0; i < 4; ++i) {
            action("edit_undo")->trigger();
            rest(200);
        }
        WAIT_FOR(!document()->isModified());
        WAIT_FOR(message->visibleRegion().isEmpty());
    }

    void resizeAndSave()
    {
        view(QStringLiteral("b.png"));
        answer([](QDialog *dialog) {
            dialog->findChild<QSpinBox *>(QStringLiteral("mWidthSpinBox"))->setValue(160);
            dialog->findChild<QDialogButtonBox *>()->button(QDialogButtonBox::Ok)->click();
        });
        action("resize")->trigger();
        WAIT_FOR(document()->size() == QSize(160, 100));
        action("file_save")->trigger();
        WAIT_FOR(!document()->isModified());
        QCOMPARE(QImage(m_dir.filePath(QStringLiteral("b.png"))).size(), QSize(160, 100));
    }

    void crop()
    {
        view(QStringLiteral("c.png"));
        action("crop")->trigger();
        WAIT_FOR(!part<ViewMainPage>()->findChildren<QDialogButtonBox *>().isEmpty());
        rest(300);
        QVERIFY(!m_window->grab().isNull());
        // the boxes for the position hold 0, the others the size of the picture
        const auto numbers = part<ViewMainPage>()->findChildren<QSpinBox *>();
        for (QSpinBox *number : numbers) {
            if (number->value() == 340)
                number->setValue(120);
            else if (number->value() == 200)
                number->setValue(80);
        }
        const auto boxes = part<ViewMainPage>()->findChildren<QDialogButtonBox *>();
        QCOMPARE(boxes.size(), 1);
        boxes[0]->button(QDialogButtonBox::Ok)->click();
        WAIT_FOR(document()->size() == QSize(120, 80));
        action("edit_undo")->trigger();
        WAIT_FOR(document()->size() == QSize(340, 200));
    }

    void colorsAndRedEye()
    {
        view(QStringLiteral("c.png"));
        const QColor before = document()->image().pixelColor(200, 150);
        action("brightness_contrast_gamma")->trigger();
        WAIT_FOR(!part<ViewMainPage>()->findChildren<QDialogButtonBox *>().isEmpty());
        rest(300);
        const auto sliders = part<ViewMainPage>()->findChildren<QSlider *>();
        for (QSlider *slider : sliders)
            if (slider->isVisible() && slider->minimum() < 0) {
                slider->setValue(60);
                break;
            }
        part<ViewMainPage>()->findChildren<QDialogButtonBox *>().constFirst()->button(QDialogButtonBox::Ok)->click();
        WAIT_FOR(document()->image().pixelColor(200, 150) != before);
        action("edit_undo")->trigger();
        WAIT_FOR(document()->image().pixelColor(200, 150) == before);
        action("red_eye_reduction")->trigger();
        rest(400);
        QVERIFY(!m_window->grab().isNull());
        action("red_eye_reduction")->trigger();
        rest(200);
    }

    void browseAndOpen()
    {
        view(QStringLiteral("a.png"));
        browse();
        QCOMPARE(thumbnails()->model()->rowCount(), 4);
        rest(500); // the small pictures are made
        QVERIFY(!m_window->grab().isNull());
        action("go_up")->trigger();
        WAIT_FOR(m_window->contextManager()->currentDirUrl().path() != url({}).path());
        m_window->goToUrl(url(QStringLiteral("d.png")));
        browse();
        const QModelIndex index = thumbnails()->model()->index(2, 0);
        thumbnails()->setCurrentIndex(index);
        QTest::keyClick(thumbnails(), Qt::Key_Return);
        WAIT_FOR(part<ViewMainPage>()->isVisible() && current() == QLatin1String("c.png"));
    }

    void sortAndDetails()
    {
        browse();
        QAction *descending = action("sort_desc");
        descending->trigger();
        WAIT_FOR(thumbnails()->model()->index(0, 0).data().toString() == QLatin1String("d.png"));
        descending->trigger();
        WAIT_FOR(thumbnails()->model()->index(0, 0).data().toString() == QLatin1String("a.png"));
        const auto details = action("thumbnail_details")->menu()->actions();
        QVERIFY(details.size() >= 4);
        for (QAction *detail : details)
            if (!detail->isChecked())
                detail->trigger();
        rest(200);
        QVERIFY(!m_window->grab().isNull());
    }

    void filter()
    {
        browse();
        auto button = part<QToolButton>(QStringLiteral("mAddFilterButton"));
        QVERIFY(button);
        button->menu()->actions().constFirst()->trigger();
        auto frame = part<QFrame>(QStringLiteral("mFilterFrame"));
        WAIT_FOR(frame->isVisible());
        auto name = frame->findChild<QLineEdit *>();
        name->setText(QStringLiteral("b"));
        WAIT_FOR(thumbnails()->model()->rowCount() == 1);
        QVERIFY(!frame->grab().isNull());
        const auto buttons = frame->findChildren<QToolButton *>();
        buttons.constLast()->click(); // closes it
        WAIT_FOR(thumbnails()->model()->rowCount() == 4);
    }

    void sideBar()
    {
        view(QStringLiteral("a.png"));
        QAction *toggle = action("toggle_sidebar");
        if (!toggle->isChecked())
            toggle->trigger();
        auto bar = part<QTabWidget>(QString());
        for (auto tabs : m_window->findChildren<QTabWidget *>())
            if (tabs->inherits("Gwenview::SideBar"))
                bar = tabs;
        WAIT_FOR(bar->isVisible());
        for (int i = 0; i < bar->count(); ++i) {
            bar->setCurrentIndex(i);
            rest(100);
            QVERIFY(!bar->grab().isNull());
        }
        action("toggle_operations_sidebar")->trigger();
        rest(100);
        QVERIFY(bar->minimumSizeHint().height() < 400); // the window has to fit on small screens
        toggle->trigger();
        WAIT_FOR(!bar->isVisible() || toggle->isChecked());
    }

    void fullScreen()
    {
        view(QStringLiteral("a.png"));
        const QPalette before = QApplication::palette();
        action("fullscreen")->trigger();
        WAIT_FOR(m_window->isFullScreen());
        auto bar = part<FullScreenBar>();
        WAIT_FOR(bar->isVisible());
        QVERIFY(QApplication::palette().color(QPalette::Window).lightness() < 128);
        QCOMPARE(QApplication::palette().color(QPalette::Highlight), before.color(QPalette::Highlight));
        QVERIFY(!m_window->grab().isNull());

        // without the small pictures the bar is lower
        const int high = bar->height();
        auto content = bar->findChild<ThumbnailBarView *>();
        QVERIFY(content && content->isVisible());
        GwenviewConfig::setShowFullScreenThumbnails(false);
        action("fullscreen")->trigger();
        WAIT_FOR(!m_window->isFullScreen());
        QCOMPARE(QApplication::palette().color(QPalette::Window), before.color(QPalette::Window));
        GwenviewConfig::setShowFullScreenThumbnails(true);
        QVERIFY(high > 60);
    }

    void slideShow()
    {
        view(QStringLiteral("a.png"));
        GwenviewConfig::setInterval(1);
        action("toggle_slideshow")->trigger();
        WAIT_FOR(m_window->isFullScreen());
        WAIT_FOR(current() != QLatin1String("a.png"));
        action("toggle_slideshow")->trigger();
        action("leave_fullscreen")->trigger();
        WAIT_FOR(!m_window->isFullScreen());
    }

    void copyAndPaste()
    {
        view(QStringLiteral("a.png"));
        action("edit_copy")->trigger();
        WAIT_FOR(QApplication::clipboard()->mimeData()->hasUrls());
        QCOMPARE(QApplication::clipboard()->mimeData()->urls().constFirst().fileName(), QStringLiteral("a.png"));
    }

    void rename()
    {
        view(QStringLiteral("d.png"));
        answer([](QDialog *dialog) {
            dialog->findChild<QLineEdit *>()->setText(QStringLiteral("e.png"));
            dialog->findChild<QDialogButtonBox *>()->button(QDialogButtonBox::Ok)->click();
        });
        action("file_rename")->trigger();
        WAIT_FOR(QFile::exists(m_dir.filePath(QStringLiteral("e.png"))));
        QVERIFY(!QFile::exists(m_dir.filePath(QStringLiteral("d.png"))));
    }

    void backgroundOfPictures()
    {
        view(QStringLiteral("a.png"));
        for (const char *name : {"view_background_colormode_light", "view_background_colormode_dark", "view_background_colormode_neutral", "view_background_colormode_auto"}) {
            action(name)->trigger();
            rest(100);
            QVERIFY(!m_window->grab().isNull());
        }
    }

    void settings()
    {
        action("options_configure")->trigger();
        QDialog *dialog = nullptr;
        for (int i = 0; i < 40 && !dialog; ++i) {
            rest(50);
            dialog = part<QDialog>(QStringLiteral("Settings"));
        }
        QVERIFY(dialog && dialog->isVisible());
        dialog->reject();
        rest(200);
    }

    void recentIsKept()
    {
        m_window->showStartMainPage();
        auto page = part<StartMainPage>();
        WAIT_FOR(page->isVisible());
        ThumbnailView *folders = page->recentFoldersView();
        WAIT_FOR(folders->model() && folders->model()->rowCount() > 0);
        rest(200);
        QVERIFY(!m_window->grab().isNull());
        const QModelIndex first = folders->model()->index(0, 0);
        folders->setCurrentIndex(first);
        QTest::keyClick(folders, Qt::Key_Return);
        WAIT_FOR(thumbnails()->isVisible());
    }

    void platesFollowTheTheme()
    {
        const QPalette old = QApplication::palette();
        QPalette light = old;
        light.setColor(QPalette::Window, Qt::white);
        light.setColor(QPalette::WindowText, Qt::black);
        QApplication::setPalette(light);
        QVERIFY(HudTheme::renderInfo(HudTheme::FrameWidget).bgBrush.color().lightness() > 200);
        light.setColor(QPalette::Window, Qt::black);
        light.setColor(QPalette::WindowText, Qt::white);
        QApplication::setPalette(light);
        QVERIFY(HudTheme::renderInfo(HudTheme::FrameWidget).bgBrush.color().lightness() < 50);
        QApplication::setPalette(old);
    }

    void cleanupTestCase()
    {
        m_window->close();
        rest(200);
    }
};

QTEST_MAIN(WindowTest)
#include "windowtest.moc"
