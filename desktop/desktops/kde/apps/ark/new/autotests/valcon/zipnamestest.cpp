// The names of files in ZIP archives from Windows computers in other languages.
// SPDX-License-Identifier: GPL-2.0-or-later
#include "zipnames.h"

#include <QTemporaryDir>
#include <QTest>

class ZipNamesTest : public QObject
{
    Q_OBJECT

    static QByteArray in(const char *page, const QString &text)
    {
        QStringEncoder encoder(page, QStringConverter::Flag::Stateless);
        return encoder.encode(text);
    }

private Q_SLOTS:
    void pages_data()
    {
        QTest::addColumn<QStringList>("languages");
        QTest::addColumn<QByteArray>("page");
        QTest::addColumn<QStringList>("names");
        const QStringList english{QStringLiteral("en-US")};
        QTest::newRow("german") << english << QByteArray("ibm-437") << QStringList{QStringLiteral("Übung für Jürgen.txt"), QStringLiteral("Grüße/Straße.pdf")};
        QTest::newRow("french") << english << QByteArray("ibm-437") << QStringList{QStringLiteral("été à la plage.jpg")};
        QTest::newRow("portuguese") << english << QByteArray("ibm-850") << QStringList{QStringLiteral("Declaração.pdf"), QStringLiteral("Não.txt")};
        QTest::newRow("danish") << english << QByteArray("ibm-850") << QStringList{QStringLiteral("Smørrebrød.txt")};
        QTest::newRow("russian") << english << QByteArray("ibm-866") << QStringList{QStringLiteral("Отчёт.txt")};
        QTest::newRow("russian folder") << english << QByteArray("ibm-866") << QStringList{QStringLiteral("Документы/Договор № 5.docx"), QStringLiteral("фото.jpg")};
        QTest::newRow("arabic") << english << QByteArray("ibm-720") << QStringList{QStringLiteral("التقرير السنوي.docx"), QStringLiteral("صورة.jpg")};
        QTest::newRow("one arabic") << english << QByteArray("ibm-720") << QStringList{QStringLiteral("تقرير.txt")};
        QTest::newRow("russian in egypt") << QStringList{QStringLiteral("ar-EG")} << QByteArray("ibm-866") << QStringList{QStringLiteral("отчет.txt"), QStringLiteral("Договор.docx")};
        QTest::newRow("japanese") << english << QByteArray("windows-31j") << QStringList{QStringLiteral("報告書.txt"), QStringLiteral("お知らせ.pdf")};
        QTest::newRow("chinese") << english << QByteArray("GB18030") << QStringList{QStringLiteral("年度报告.docx"), QStringLiteral("会议记录.txt")};
        QTest::newRow("arabic at home") << QStringList{QStringLiteral("ar-EG")} << QByteArray("ibm-720") << QStringList{QStringLiteral("تقرير.txt")};
        QTest::newRow("korean at home") << QStringList{QStringLiteral("ko-KR")} << QByteArray("windows-949") << QStringList{QStringLiteral("보고서.hwp")};
        QTest::newRow("greek at home") << QStringList{QStringLiteral("el-GR")} << QByteArray("ibm-737") << QStringList{QStringLiteral("Έγγραφο.docx")};
        QTest::newRow("german in russia") << QStringList{QStringLiteral("ru-RU")} << QByteArray("ibm-437") << QStringList{QStringLiteral("Übung.txt")};
    }
    void pages()
    {
        QFETCH(QStringList, languages);
        QFETCH(QByteArray, page);
        QFETCH(QStringList, names);
        QList<QByteArray> raw;
        for (const QString &name : std::as_const(names))
            raw += in(page.constData(), name);
        QByteArray found = ZipNames::codePage(raw, languages);
        if (found.isEmpty())
            found = "ibm-437";
        QStringDecoder decoder(found.constData(), QStringConverter::Flag::Stateless);
        for (qsizetype i = 0; i < names.size(); ++i)
            QCOMPARE(QString(decoder.decode(raw[i])), names[i]);
    }

    void archive()
    {
        QTemporaryDir folder;
        const QByteArray file = QFile::encodeName(folder.filePath(QStringLiteral("a.zip")));
        const QByteArray russian = in("ibm-866", QStringLiteral("Отчёт.txt")), utf8 = "Grüße.txt";
        zip_t *archive = zip_open(file.constData(), ZIP_CREATE, nullptr);
        QVERIFY(archive);
        for (const QByteArray &name : {russian, utf8, QByteArray("plain.txt")})
            QVERIFY(zip_file_add(archive, name.constData(), zip_source_buffer(archive, "text", 4, 0), name == utf8 ? ZIP_FL_ENC_UTF_8 : ZIP_FL_ENC_CP437) >= 0);
        QCOMPARE(zip_close(archive), 0);

        archive = zip_open(file.constData(), 0, nullptr);
        QVERIFY(archive);
        QCOMPARE(QByteArray(zip_get_name(archive, 0, ZIP_FL_ENC_RAW)), russian);
        ZipNames::repair(archive);
        QCOMPARE(QString::fromUtf8(zip_get_name(archive, 0, ZIP_FL_ENC_GUESS)), QStringLiteral("Отчёт.txt"));
        QCOMPARE(QByteArray(zip_get_name(archive, 1, ZIP_FL_ENC_GUESS)), utf8);
        QCOMPARE(QByteArray(zip_get_name(archive, 2, ZIP_FL_ENC_GUESS)), QByteArray("plain.txt"));
        zip_file_t *entry = zip_fopen(archive, "Отчёт.txt", 0);
        QVERIFY(entry);
        char text[5] = {};
        QCOMPARE(zip_fread(entry, text, 4), 4);
        QCOMPARE(text, "text");
        zip_fclose(entry);
        zip_discard(archive);
    }
};

QTEST_GUILESS_MAIN(ZipNamesTest)
#include "zipnamestest.moc"
