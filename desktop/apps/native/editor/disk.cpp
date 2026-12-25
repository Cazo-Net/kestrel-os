#include "disk.h"

#include <KTextEditor/Document>
#include <KTextEditor/View>
#include <QCryptographicHash>
#include <QElapsedTimer>
#include <QFileInfo>
#include <QStorageInfo>

#include <algorithm>
#include <sys/stat.h>

using namespace std::chrono_literals;
using KTextEditor::Document;

Disk::Disk(Document *document)
	: QObject(document), m_document(document)
{
	m_again.setSingleShot(true);
	connect(&m_again, &QTimer::timeout, this, &Disk::again);
	/* KDirWatch, which looks after the file for KTextEditor, compares times in whole seconds. A program that
	 * writes the file right after it was opened or saved, as those do that put code in order, would go unnoticed. */
	m_later.setSingleShot(true);
	m_later.setInterval(1100ms);
	connect(&m_later, &QTimer::timeout, this, &Disk::look);
	connect(document, &KParts::ReadOnlyPart::started, this, &Disk::note);
	connect(document, &Document::documentSavedOrUploaded, this, &Disk::note);

	connect(document, &Document::modifiedOnDisk, this, [this](Document *, bool changed, Document::ModifiedOnDiskReason why) {
		if (!changed)
			return;
		m_known = stamp();
		if (!m_document->isModified() && why == Document::OnDiskModified) {
			if (!m_again.isActive())
				m_again.start();
			return;
		}
		for (KTextEditor::View *v : m_document->views()) {
			if (v->hasFocus())
				Q_EMIT v->focusIn(v);	// this is when KTextEditor asks what to do
		}
	});
}

bool Disk::room(const QString &path, qint64 bytes)
{
	const QString real = QFileInfo(path).canonicalFilePath();	// nothing for a new file
	const QStorageInfo disk(QFileInfo(real.isEmpty() ? path : real).absolutePath());
	constexpr qint64 SPARE = 64 * 1024;	// for the folder's own entry, and for what else is written meanwhile
	return !disk.isValid() || disk.bytesTotal() <= 0 || disk.bytesAvailable() >= bytes + SPARE;
}

Disk::Stamp Disk::stamp() const
{
	struct stat s;
	const QUrl url = m_document->url();
	if (!url.isLocalFile() || stat(QFile::encodeName(url.toLocalFile()).constData(), &s) || !S_ISREG(s.st_mode))
		return {};
	return {s.st_ino, s.st_size, s.st_mtim.tv_sec, s.st_mtim.tv_nsec};
}

void Disk::note()
{
	m_known = stamp();
	m_later.start();
}

void Disk::look()
{
	const Stamp now = stamp();
	if (now == m_known || now == Stamp())
		return;
	m_known = now;
	const QString path = m_document->url().toLocalFile();
	QFile file(path);
	QCryptographicHash hash(QCryptographicHash::Sha1);	// as Document::checksum() describes it
	if (file.open(QIODevice::ReadOnly)) {
		hash.addData("blob " + QByteArray::number(file.size()) + '\0');
		hash.addData(&file);
	}
	if (hash.result() == m_document->checksum())
		return;
	for (const QString &name : {path, QFileInfo(path).canonicalFilePath()})
		QMetaObject::invokeMethod(m_document, "slotModOnHdDirty", Q_ARG(QString, name));
}

/** Without changes here, the new text comes by itself. A long log that grows is not read again all the time. */
void Disk::again()
{
	if (m_document->isModified() || stamp() == Stamp())
		return;
	QElapsedTimer time;
	time.start();
	m_document->documentReload();
	m_again.setInterval(int(std::min<qint64>(60'000, 200 + time.elapsed() * 10)));
}
