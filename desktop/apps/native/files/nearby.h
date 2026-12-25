/* The computers on the same network that share folders. */
#pragma once
#include <QHash>
#include <QHostAddress>
#include <QObject>
#include <QTimer>

class QUdpSocket;

/** Windows answers a call to everyone from its own side, which Valcon's firewall refuses. So each address is
    asked in turn whether it shares folders, and only when someone presses the button: a network sees that. */
class Nearby : public QObject
{
	Q_OBJECT

public:
	explicit Nearby(QObject *parent = nullptr);

	/** Security mode is on. A file of it that can't be read counts as on, as it does there. */
	static bool isQuiet(const QString &state = QStringLiteral("/var/lib/valcon-security/state.json"));
	/** Every other address of the networks that this computer is in, at most 254 in each. */
	static QList<QHostAddress> addresses();
	void look(const QList<QHostAddress> &addresses, quint16 share = 445, quint16 names = 137);

	static QByteArray question();
	/** The name of a computer from its answer, or nothing. The answer can hold anything. */
	static QString name(const QByteArray &answer);

Q_SIGNALS:
	void found(const QString &address);
	void named(const QString &address, const QString &name);
	void finished();

private:
	void next();
	void done();

	QList<QHostAddress> m_left;
	QUdpSocket *m_names;
	QTimer m_wait;	// for the last names
	quint16 m_share = 0;
	quint16 m_namePort = 0;
	int m_asking = 0;
};
