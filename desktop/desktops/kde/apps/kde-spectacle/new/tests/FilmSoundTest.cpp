/* SPDX-FileCopyrightText: 2026 CAZO NET
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "../valcon/filmsound.h"

#include <QTemporaryFile>
#include <QTest>

using namespace Qt::StringLiterals;

class FilmSoundTest : public QObject
{
    Q_OBJECT
private Q_SLOTS:
    void onlyFilmsHaveSound()
    {
        QVERIFY(FilmSound::fits(u"/a/film.mp4"_s));
        QVERIFY(FilmSound::fits(u"/a/film.webm"_s));
        QVERIFY(!FilmSound::fits(u"/a/film.gif"_s));
        QVERIFY(!FilmSound::fits(u"/a/film.webp"_s));
    }

    void lengthIsThatOfTheSound()
    {
        QTemporaryFile file;
        QVERIFY(file.open());
        file.write(QByteArray(48000 * 4 * 3 / 2, '\0'));
        file.flush();
        QCOMPARE(FilmSound::length(file.fileName()), 1500);
        QCOMPARE(FilmSound::length(u"/no/such/file"_s), 0);
    }

    void soundStartsWithThePicture()
    {
        const auto given = FilmSound::arguments(u"/t/a.mp4"_s, {{u"/t/computer"_s, -250}, {u"/t/microphone"_s, 80}}, u"/t/b.mp4"_s);
        const auto first = given.indexOf(u"/t/computer"_s), second = given.indexOf(u"/t/microphone"_s);
        QVERIFY(first > 0 && second > first);
        QCOMPARE(given.count(u"-ss"_s), 1); // what was heard before the first picture is left out
        QVERIFY(given.indexOf(u"-ss"_s) < first);
        QCOMPARE(given.at(given.indexOf(u"-ss"_s) + 1), u"250ms"_s);
        const auto filter = given.at(given.indexOf(u"-filter_complex"_s) + 1);
        QVERIFY(filter.contains(u"[1:a]adelay=0:all=1"_s));
        QVERIFY(filter.contains(u"[2:a]adelay=80:all=1"_s));
        QVERIFY(filter.contains(u"[t1][t2]amix=inputs=2"_s));
        QVERIFY(given.contains(u"aac"_s));
        QVERIFY(given.contains(u"-bsf:v"_s)); // phones refuse the level that the recorder writes
        QCOMPARE(given.last(), u"/t/b.mp4"_s);
        QVERIFY(!FilmSound::arguments(u"/t/a.mp4"_s, {}, u"/t/b.mp4"_s).contains(u"-filter_complex"_s));
        const auto webm = FilmSound::arguments(u"/t/a.webm"_s, {{u"/t/computer"_s, 0}}, u"/t/b.webm"_s);
        QVERIFY(webm.contains(u"libopus"_s));
        QVERIFY(!webm.contains(u"-bsf:v"_s));
    }
};

QTEST_GUILESS_MAIN(FilmSoundTest)

#include "FilmSoundTest.moc"
