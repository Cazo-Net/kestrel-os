/* SPDX-FileCopyrightText: 2026 CAZO NET
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#include "filmsound.h"

#include <QDebug>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QStandardPaths>
#include <QTimer>

#include <algorithm>
#include <csignal>
#include <utility>

#include <sys/prctl.h>

using namespace Qt::StringLiterals;

static constexpr int RATE = 48000;
static constexpr int FRAME = 4; // two channels of 16 bits

bool FilmSound::fits(const QString &film)
{
    return film.endsWith(u".mp4"_s) || film.endsWith(u".webm"_s);
}

void FilmSound::start(bool computer, bool microphone)
{
    m_recorders.clear();
    m_folder.reset();
    m_picture = QDateTime::currentMSecsSinceEpoch();
    m_end = 0;
    // An hour is 700 MB until it is in the film, too much for /tmp, which is in memory
    const auto place = QStandardPaths::writableLocation(QStandardPaths::CacheLocation);
    QDir().mkpath(place);
    for (const auto &left : QDir(place).entryList({u"sound-*"_s}, QDir::Dirs)) {
        QDir(place + u'/' + left).removeRecursively(); // from a crash
    }
    m_folder = std::make_unique<QTemporaryDir>(place + u"/sound-XXXXXX"_s);
    if (computer) {
        record(u"computer"_s, {u"-P"_s, u"{ stream.capture.sink = true }"_s});
    }
    if (microphone) {
        record(u"microphone"_s, {});
    }
}

void FilmSound::record(const QString &file, const QStringList &options)
{
    auto recorder = std::make_unique<QProcess>();
    recorder->setProcessChannelMode(QProcess::ForwardedErrorChannel);
    // Without a header the length of the file is that of the sound. pw-record 1.4 writes
    // such sound to its output, whatever file it is given.
    recorder->setStandardOutputFile(m_folder->filePath(file));
    recorder->setChildProcessModifier([] {
        ::prctl(PR_SET_PDEATHSIG, SIGTERM); // or it goes on after a crash and fills the disk
    });
    recorder->start(u"pw-record"_s,
                    QStringList{u"--raw"_s, u"--rate=%1"_s.arg(RATE), u"--channels=2"_s, u"--format=s16"_s} + options + QStringList{u"-"_s});
    m_recorders.push_back(std::move(recorder));
}

void FilmSound::pictureStarted()
{
    m_picture = QDateTime::currentMSecsSinceEpoch();
}

qint64 FilmSound::length(const QString &file)
{
    return QFileInfo(file).size() / FRAME * 1000 / RATE;
}

void FilmSound::stop()
{
    if (m_end) {
        return;
    }
    // The sound is measured from its end, because a recorder takes a while until it hears something
    m_end = QDateTime::currentMSecsSinceEpoch();
    for (const auto &recorder : m_recorders) {
        if (recorder->state() == QProcess::Running) {
            ::kill(recorder->processId(), SIGINT);
            QTimer::singleShot(3000, recorder.get(), &QProcess::kill);
        }
    }
}

void FilmSound::addTo(const QString &film)
{
    m_film = film;
    for (const auto &recorder : m_recorders) {
        connect(recorder.get(), &QProcess::finished, this, &FilmSound::joinWhenEnded);
    }
    QTimer::singleShot(0, this, &FilmSound::joinWhenEnded);
}

void FilmSound::joinWhenEnded()
{
    const bool ended = std::all_of(m_recorders.cbegin(), m_recorders.cend(), [](const auto &recorder) {
        return recorder->state() == QProcess::NotRunning;
    });
    if (ended && !m_film.isEmpty()) {
        join(std::exchange(m_film, QString()));
    }
}

QStringList FilmSound::arguments(const QString &film, const QList<Track> &tracks, const QString &output)
{
    QStringList given{u"-nostdin"_s, u"-loglevel"_s, u"error"_s, u"-y"_s, u"-i"_s, film};
    QString filter;
    for (qsizetype i = 0; i < tracks.size(); ++i) {
        const auto late = tracks[i].lateMs;
        if (late < 0) {
            given << u"-ss"_s << u"%1ms"_s.arg(-late);
        }
        given << u"-f"_s << u"s16le"_s << u"-ar"_s << QString::number(RATE) << u"-ac"_s << u"2"_s << u"-i"_s << tracks[i].file;
        filter += u"[%1:a]adelay=%2:all=1[t%1];"_s.arg(i + 1).arg(qMax<qint64>(0, late));
    }
    for (qsizetype i = 0; i < tracks.size(); ++i) {
        filter += u"[t%1]"_s.arg(i + 1);
    }
    given << u"-map"_s << u"0:v"_s << u"-c:v"_s << u"copy"_s;
    if (!tracks.isEmpty()) {
        filter += u"amix=inputs=%1:normalize=0,alimiter=level=0[sound]"_s.arg(tracks.size());
        given << u"-filter_complex"_s << filter << u"-map"_s << u"[sound]"_s;
    }
    if (output.endsWith(u".mp4"_s)) {
        // KDE's recorder says that it makes 1000 pictures a second. That gives the film a level
        // that phones refuse. It makes 60 at most.
        given << u"-bsf:v"_s << u"h264_metadata=tick_rate=120:level=auto"_s;
    }
    given << (output.endsWith(u".mp4"_s) ? QStringList{u"-c:a"_s, u"aac"_s, u"-b:a"_s, u"160k"_s, u"-movflags"_s, u"+faststart"_s}
                                         : QStringList{u"-c:a"_s, u"libopus"_s, u"-b:a"_s, u"128k"_s});
    return given << output;
}

void FilmSound::join(const QString &film)
{
    QList<Track> tracks;
    for (const auto &name : {u"computer"_s, u"microphone"_s}) {
        const auto file = m_folder->filePath(name);
        if (const auto ms = length(file); ms > 0) {
            tracks.append({file, m_end - ms - m_picture});
        }
    }
    if (!fits(film) || (tracks.isEmpty() && !film.endsWith(u".mp4"_s))) {
        m_folder.reset();
        Q_EMIT finished();
        return;
    }
    const auto output = m_folder->filePath(u"film."_s + QFileInfo(film).suffix());
    auto ffmpeg = new QProcess(this);
    ffmpeg->setProcessChannelMode(QProcess::ForwardedChannels);
    auto done = [this, ffmpeg, film, output](bool good) {
        ffmpeg->disconnect(this);
        ffmpeg->deleteLater();
        // The silent film only goes away when the one with sound is there
        if (!good || !QFile::exists(output) || !QFile::rename(output, film + u".sound"_s) || !QFile::remove(film) || !QFile::rename(film + u".sound"_s, film)) {
            qWarning() << "The film stays without sound";
        }
        m_folder.reset();
        Q_EMIT finished();
    };
    connect(ffmpeg, &QProcess::finished, this, [done](int code, QProcess::ExitStatus status) {
        done(code == 0 && status == QProcess::NormalExit);
    });
    connect(ffmpeg, &QProcess::errorOccurred, this, [done](QProcess::ProcessError error) {
        if (error == QProcess::FailedToStart) {
            done(false);
        }
    });
    ffmpeg->start(u"ffmpeg"_s, arguments(film, tracks, output));
}

#include "moc_filmsound.cpp"
