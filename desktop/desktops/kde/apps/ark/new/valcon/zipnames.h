// The names of the files in a ZIP archive that don't say how they are written.
// SPDX-License-Identifier: GPL-2.0-or-later
#pragma once

#include <QList>
#include <QLocale>
#include <QStringDecoder>

#include <algorithm>
#include <climits>

#include <zip.h>

// Windows writes such names in the old code page of its language, and an archive doesn't tell which one that was.
// libzip takes all of them for the American one, which made ÄΓτ±Γ of a Russian Отчёт.
namespace ZipNames
{
using Name = QByteArray;

// How many words of a text can't be right: with signs that no name has, letters of two alphabets, or a capital inside.
inline int wrongWords(const QString &text)
{
    enum { None, Latin, Cyrillic, Greek, Hebrew, Arabic, Asian } alphabet = None, before = None;
    int wrong = 0, letters = 0, foreign = 0;
    bool bad = false, small = false;
    const auto endWord = [&] {
        // Accents stand between plain letters.
        wrong += bad || (before == Latin && letters > 2 && foreign == letters);
        before = None;
        letters = foreign = 0;
        bad = small = false;
    };
    for (const char32_t c : text.toUcs4()) {
        if (c < 128 && !QChar::isLetter(c)) {
            endWord();
            continue;
        }
        switch (QChar::script(c)) {
        case QChar::Script_Latin: alphabet = Latin; break;
        case QChar::Script_Cyrillic: alphabet = Cyrillic; break;
        case QChar::Script_Greek: alphabet = Greek; break;
        case QChar::Script_Hebrew: alphabet = Hebrew; break;
        case QChar::Script_Arabic: alphabet = Arabic; break;
        default: alphabet = Asian;
        }
        const bool half = c >= 0xff61 && c <= 0xff9f; // The narrow letters of old Japanese computers.
        const bool sign = !QChar::isLetterOrNumber(c) && !QChar::isMark(c) && !(c >= 0x3000 && c < 0x3040) && !(c >= 0xff00 && c < 0xff61);
        const bool capital = QChar::isUpper(c);
        bad = bad || half || sign || c == 0xaa || c == 0xba || (before != None && before != alphabet) || (small && capital && c > 127);
        small = QChar::isLower(c);
        before = alphabet;
        ++letters;
        foreign += c > 127;
    }
    endWord();
    return wrong;
}

// The code page in which the fewest words of all names are wrong. Of several, that of the person's own language wins.
// An empty answer means the American one.
inline QByteArray codePage(const QList<Name> &names, const QStringList &languages = QLocale::system().uiLanguages())
{
    static const struct {
        const char *language, *page;
    } own[] = {{"ru", "ibm-866"},  {"uk", "ibm-866"},  {"be", "ibm-866"},    {"bg", "ibm-866"},     {"kk", "ibm-866"},     {"ar", "ibm-720"},
               {"fa", "ibm-720"},  {"el", "ibm-737"},  {"he", "ibm-862"},    {"tr", "ibm-857"},     {"cs", "ibm-852"},     {"pl", "ibm-852"},
               {"hu", "ibm-852"},  {"sk", "ibm-852"},  {"sl", "ibm-852"},    {"hr", "ibm-852"},     {"ro", "ibm-852"},     {"ja", "windows-31j"},
               {"ko", "windows-949"}, {"zh-Hant", "Big5"}, {"zh-TW", "Big5"}, {"zh-HK", "Big5"}, {"zh", "GB18030"}};
    QList<QByteArray> pages;
    for (const QString &language : languages) {
        const auto found = std::find_if(std::begin(own), std::end(own), [&](const auto &one) {
            return language == QLatin1String(one.language) || language.startsWith(QLatin1String(one.language) + QLatin1Char('-'));
        });
        if (found != std::end(own))
            pages += found->page;
    }
    pages += {"ibm-437", "ibm-850", "ibm-866", "ibm-720", "windows-31j", "GB18030"};
    QByteArray best;
    int fewest = INT_MAX;
    // Arabic text is also possible, but strange, Russian text, and the other way round. There the letters that are usual decide.
    static const QString russian = QStringLiteral("оеаинтсрвлк"), arabic = QStringLiteral("اليمونرتبةد");
    qsizetype most = 0;
    for (const QByteArray &page : std::as_const(pages)) {
        QStringDecoder decoder(page.constData(), QStringConverter::Flag::Stateless);
        if (!decoder.isValid())
            continue;
        const QString usual = page == "ibm-866" ? russian : page == "ibm-720" ? arabic : QString();
        int wrong = 0;
        qsizetype common = 0;
        for (const Name &name : names) {
            const QString text = decoder.decode(name);
            wrong += wrongWords(text);
            common += std::count_if(text.begin(), text.end(), [&](QChar c) { return usual.contains(c.toLower()); });
        }
        if (wrong < fewest || (wrong == fewest && most && common > most)) {
            fewest = wrong;
            most = common;
            best = page;
        }
    }
    return best == "ibm-437" ? QByteArray() : best;
}

// Gives the entries of an open archive the names that people gave the files. It must not be open for reading only.
// The file itself changes only if the archive is saved, and then with names that every program understands.
inline void repair(zip_t *archive)
{
    QList<Name> names;
    QList<zip_uint64_t> places;
    const zip_int64_t count = zip_get_num_entries(archive, 0);
    for (zip_int64_t i = 0; i < count; ++i) {
        const Name name = zip_get_name(archive, i, ZIP_FL_ENC_RAW);
        if (std::all_of(name.begin(), name.end(), [](char c) { return uchar(c) < 128; }) || name.isValidUtf8())
            continue;
        names += name;
        places += i;
    }
    const QByteArray page = names.isEmpty() ? QByteArray() : codePage(names);
    if (page.isEmpty())
        return;
    QStringDecoder decoder(page.constData(), QStringConverter::Flag::Stateless);
    for (qsizetype i = 0; i < names.size(); ++i) {
        const QString name = decoder.decode(names[i]);
        if (!name.contains(QChar::ReplacementCharacter))
            zip_file_rename(archive, places[i], name.toUtf8().constData(), ZIP_FL_ENC_UTF_8);
    }
}
}
