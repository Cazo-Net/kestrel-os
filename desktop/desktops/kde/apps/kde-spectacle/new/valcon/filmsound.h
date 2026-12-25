/* SPDX-FileCopyrightText: 2026 CAZO NET
 * SPDX-License-Identifier: GPL-3.0-or-later
 */

#pragma once

#include <QDateTime>
#include <QObject>
#include <QProcess>
#include <QTemporaryDir>

#include <memory>
#include <vector>

/**
 * The sound of a film of the screen. KDE's recorder only takes the picture. So PipeWire's own pw-record writes
 * the sound beside it, and ffmpeg puts both into one file when the film ends, without encoding the picture again.
 */
class FilmSound : public QObject
{
    Q_OBJECT
public:
    using QObject::QObject;

    /** Whether a film in this kind of file can have sound. */
    static bool fits(const QString &film);

    void start(bool computer, bool microphone);
    /** The first picture is taken now. */
    void pictureStarted();
    void stop();
    /** Puts the sound into the film, after stop(). finished() follows also when that did not work, and the film is silent then. */
    void addTo(const QString &film);

    struct Track {
        QString file;
        qint64 lateMs; ///< How much later than the picture it starts. Negative: before the picture
    };
    static QStringList arguments(const QString &film, const QList<Track> &tracks, const QString &output);
    /** How long the sound in a file of pw-record is, in milliseconds. */
    static qint64 length(const QString &file);

Q_SIGNALS:
    void finished();

private:
    void record(const QString &file, const QStringList &options);
    void joinWhenEnded();
    void join(const QString &film);

    std::unique_ptr<QTemporaryDir> m_folder;
    std::vector<std::unique_ptr<QProcess>> m_recorders;
    QString m_film;
    qint64 m_picture = 0;
    qint64 m_end = 0;
};
