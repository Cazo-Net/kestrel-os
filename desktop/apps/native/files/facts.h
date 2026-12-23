/* What is in a file, as far as its first bytes tell. */
#pragma once
#include <QPromise>
#include <QString>
#include <QStringList>

namespace Facts
{
struct Look {
	/** What is odd about it. Each is a fact, and none of them proves that something is wrong. */
	QStringList odd;
	/** What it really is, if the name says something else. */
	QString contents;
	/** The address that it was downloaded from, if the program that did it wrote that down. */
	QString origin;
	/** How it begins, if it is a text. */
	QString text;
};

/** Reads the beginning of a file. Can take a while on a slow disk. */
Look look(const QString &path);
/** What is in a text file, or its first half megabyte. Nothing if it is no text. */
QString text(const QString &path);
QStringList oddities(const QString &name, const QByteArray &head);
/** Fills the promise with the file's SHA-256 in hexadecimal, or with nothing if it cannot be read. */
void hash(QPromise<QString> &promise, const QString &path);
}
