// Valcon's window of the calculator: every key is there in the ways to calculate that have it, and does its work.
// SPDX-License-Identifier: GPL-3.0-or-later
#include "kcalc.h"
#include "kcalc_const_button.h"
#include "kcalc_settings.h"

#include <KActionCollection>
#include <KLocalizedString>

#include <QClipboard>
#include <QMenuBar>
#include <QTest>
#include <QToolButton>

class WindowTest : public QObject
{
    Q_OBJECT

    KCalculator *m_window = nullptr;

    template<class T = KCalcButton>
    T *child(const char *name)
    {
        T *found = m_window->findChild<T *>(QLatin1String(name));
        Q_ASSERT(found);
        return found;
    }
    void choose(const char *mode)
    {
        m_window->actionCollection()->action(QLatin1String(mode))->trigger();
        QTest::qWait(50);
    }
    void press(const QString &keys)
    {
        const auto names = keys.split(QLatin1Char(' '), Qt::SkipEmptyParts);
        for (const QString &name : names) {
            auto key = child(qPrintable(QStringLiteral("pb") + name));
            QVERIFY2(key->isVisible(), qPrintable(name + QStringLiteral(" does not show")));
            QTest::mouseClick(key, Qt::LeftButton);
        }
    }
    QString result()
    {
        return child<KCalcInputDisplay>("input_display")->text();
    }

private Q_SLOTS:
    void initTestCase()
    {
        KLocalizedString::setApplicationDomain(QByteArrayLiteral("kcalc"));
        QStandardPaths::setTestModeEnabled(true);
        KNumber::setGroupSeparator(QString());
        KNumber::setDecimalSeparator(QStringLiteral("."));
        m_window = new KCalculator;
        m_window->show();
        QVERIFY(QTest::qWaitForWindowExposed(m_window));
    }
    void cleanupTestCase()
    {
        delete m_window;
    }

    void keys_data()
    {
        QTest::addColumn<QByteArray>("mode");
        QTest::addColumn<QString>("keys");
        QTest::addColumn<QString>("result");
        const auto row = [](const char *mode, const char *keys, const char *result) {
            QTest::addRow("%s: %s", mode, keys) << QByteArray(mode) << QString::fromLatin1(keys) << QString::fromUtf8(result);
        };
        row("mode_simple", "1 2 Plus 3 4 Equal", "46");
        row("mode_simple", "9 Minus 5 6 Multiplication 0 Equal", "9");
        row("mode_simple", "7 Period 5 Division 3 Equal", "2.5");
        row("mode_simple", "ParenOpen 1 Plus 8 ParenClose Multiplication 2 Equal", "18");
        row("mode_simple", "5 0 Percent Multiplication 2 0 0 Equal", "100");
        row("mode_simple", "1 2 3 Backspace Equal", "12");
        row("mode_simple", "7 PlusMinus Equal", "−7");
        row("mode_science", "Sin 9 0 ParenClose Equal", "1");
        row("mode_science", "Cos 0 ParenClose Equal", "1");
        row("mode_science", "Tan 4 5 ParenClose Equal", "1");
        row("mode_science", "Shift Sin 1 ParenClose Shift Equal", "90");
        row("mode_science", "Hyp Sin 0 ParenClose Hyp Equal", "0");
        row("mode_science", "Log 1 0 0 0 ParenClose Equal", "3");
        row("mode_science", "Ln 1 ParenClose Equal", "0");
        row("mode_science", "I Square Equal", "−1");
        row("mode_science", "9 Square Equal", "81");
        row("mode_science", "Sqrt 8 1 ParenClose Equal", "9");
        row("mode_science", "2 Power 1 0 Equal", "1024");
        row("mode_science", "4 Reci Equal", "0.25");
        row("mode_science", "5 Factorial Equal", "120");
        row("mode_science", "1 7 Mod 5 Equal", "2");
        row("mode_science", "5 EE 3 Equal", "5000");
        row("mode_numeral", "1 2 AND 1 0 Equal", "8");
        row("mode_numeral", "1 2 OR 3 Equal", "15");
        row("mode_numeral", "6 XOR 3 Equal", "5");
        row("mode_numeral", "3 Lsh 4 Equal", "48");
        row("mode_numeral", "4 8 Rsh 4 Equal", "3");
        row("mode_numeral", "Cmp 7 AND 1 5 Equal", "8");
    }
    void keys()
    {
        QFETCH(QByteArray, mode);
        QFETCH(QString, keys);
        QFETCH(QString, result);
        choose(mode.constData());
        press(QStringLiteral("AllClear"));
        press(keys);
        QCOMPARE(this->result().remove(QLatin1Char('=')).replace(QLatin1Char('-'), QChar(0x2212)), result);
    }

    void memory()
    {
        choose("mode_science");
        press(QStringLiteral("AllClear 4 2 Equal MemStore AllClear MemRecall Equal"));
        QCOMPARE(result(), QStringLiteral("42"));
        press(QStringLiteral("AllClear 8 Equal MemPlusMinus AllClear MemRecall Equal"));
        QCOMPARE(result(), QStringLiteral("50"));
        press(QStringLiteral("MemClear"));
        QVERIFY(!child("pbMemRecall")->isEnabled());
    }

    void statistics()
    {
        choose("mode_statistics");
        press(QStringLiteral("AllClear CSt 2 Dat 4 Dat 9 Dat"));
        press(QStringLiteral("NData"));
        QVERIFY(child<KCalcDisplay>("calc_display")->text().contains(QLatin1Char('3')));
        press(QStringLiteral("AllClear Mean"));
        QVERIFY(child<KCalcDisplay>("calc_display")->text().contains(QLatin1Char('5')));
        press(QStringLiteral("AllClear Med"));
        QVERIFY(child<KCalcDisplay>("calc_display")->text().contains(QLatin1Char('4')));
        press(QStringLiteral("AllClear Sd AllClear CSt"));
    }

    void hexadecimal()
    {
        choose("mode_numeral");
        auto base = child<QComboBox>("numeralSystemComboBox");
        QVERIFY(base->isVisible());
        base->setCurrentIndex(base->findData(16));
        press(QStringLiteral("AllClear A B Plus C D E F Equal"));
        QCOMPARE(result().toUpper(), QStringLiteral("CE9A"));
        base->setCurrentIndex(base->findData(10));
        QVERIFY(!child("pbA")->isEnabled());

        press(QStringLiteral("AllClear 5"));
        m_window->actionCollection()->action(QStringLiteral("show_bitset"))->setChecked(true);
        auto bits = child<KCalcBitset>("mBitset");
        QVERIFY(bits->isVisible());
        m_window->actionCollection()->action(QStringLiteral("show_bitset"))->setChecked(false);
    }

    void constants()
    {
        choose("mode_science");
        auto show = m_window->actionCollection()->action(QStringLiteral("show_constants"));
        show->setChecked(true);
        KCalcSettings::setValueConstant(0, QStringLiteral("7"));
        press(QStringLiteral("AllClear C1 Plus 1 Equal"));
        for (int i = 1; i <= 6; ++i) {
            QVERIFY(child(qPrintable(QStringLiteral("pbC%1").arg(i)))->isVisible());
        }
        show->setChecked(false);
        QVERIFY(!child("pbC1")->isVisible());
    }

    // The same key twice in a moment, as fast typing does it
    void typing()
    {
        choose("mode_simple");
        press(QStringLiteral("AllClear"));
        child<KCalcDisplay>("calc_display")->setFocus();
        QTest::keyClicks(m_window, QStringLiteral("2255+11"));
        QTest::keyClick(m_window, Qt::Key_Return);
        QCOMPARE(result(), QStringLiteral("2266"));
        m_window->actionCollection()->action(QStringLiteral("edit_copy"))->trigger();
        QCOMPARE(QGuiApplication::clipboard()->text(), QStringLiteral("2266"));
        QTest::keyClicks(m_window, QStringLiteral("8+9"));
        m_window->actionCollection()->action(QStringLiteral("edit_copy"))->trigger();
        QCOMPARE(QGuiApplication::clipboard()->text(), QStringLiteral("17"));
    }

    void history()
    {
        auto show = m_window->actionCollection()->action(QStringLiteral("show_history"));
        auto list = child<KCalcHistory>("calc_history");
        press(QStringLiteral("AllClear"));
        if (!show->isChecked()) {
            QTest::keyClick(m_window, Qt::Key_H, Qt::ControlModifier); // the menus are hidden, their keys still work
        }
        QTRY_VERIFY(list->isVisible());
        press(QStringLiteral("7 Multiplication 8 Equal"));
        QVERIFY(list->toPlainText().contains(QStringLiteral("56")));
        show->setChecked(false);
        QVERIFY(!list->isVisible());
    }

    // The button at the top offers what the menus had
    void menu()
    {
        QVERIFY(!m_window->menuBar()->isVisible());
        choose("mode_science");
        QMenu *menu = nullptr;
        const auto buttons = m_window->findChildren<QToolButton *>();
        for (QToolButton *button : buttons) {
            menu = button->menu() ? button->menu() : menu;
        }
        QVERIFY(menu);
        Q_EMIT menu->aboutToShow();
        QStringList names;
        const auto actions = menu->actions();
        for (QAction *action : actions) {
            names += action->objectName();
        }
        for (const char *name : {"edit_paste", "edit_copy", "show_constants", "show_history", "options_configure", "options_configure_keybinding", "help_about_app", "file_quit"}) {
            QVERIFY2(names.contains(QLatin1String(name)), name);
        }
    }
};

QTEST_MAIN(WindowTest)
#include "windowtest.moc"
