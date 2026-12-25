#include "nearby.h"

#include <QFile>
#include <QJsonDocument>
#include <QNetworkInterface>
#include <QNetworkProxy>
#include <QTcpSocket>
#include <QUdpSocket>

#include <algorithm>
#include <chrono>

using namespace std::chrono_literals;

static constexpr int AT_ONCE = 64;
static constexpr int NAMES = 56;	// where the number of names is in an answer
static constexpr int NAME = 18;	// 15 letters, the kind, and two bytes of flags

Nearby::Nearby(QObject *parent)
	: QObject(parent)
	, m_names(new QUdpSocket(this))
{
	m_wait.setSingleShot(true);
	m_wait.setInterval(1s);
	connect(&m_wait, &QTimer::timeout, this, &Nearby::finished);
	connect(m_names, &QUdpSocket::readyRead, this, [this] {
		while (m_names->hasPendingDatagrams()) {
			QByteArray answer(m_names->pendingDatagramSize(), 0);
			QHostAddress from;
			m_names->readDatagram(answer.data(), answer.size(), &from);
			if (const QString said = name(answer); !said.isEmpty())
				Q_EMIT named(QHostAddress(from.toIPv4Address()).toString(), said);
		}
	});
}

bool Nearby::isQuiet(const QString &state)
{
	QFile file(state);
	if (!file.open(QIODevice::ReadOnly))
		return file.exists();
	const QJsonDocument said = QJsonDocument::fromJson(file.readAll());
	return !said.isObject() || said[QLatin1String("mode")].toBool(true);
}

QList<QHostAddress> Nearby::addresses()
{
	QList<QHostAddress> all, own;
	const auto interfaces = QNetworkInterface::allInterfaces();
	for (const QNetworkInterface &i : interfaces) {
		// not into a VPN, where the other computers are somebody else's
		if (!i.flags().testFlags(QNetworkInterface::IsRunning | QNetworkInterface::CanBroadcast) || i.flags().testAnyFlags(QNetworkInterface::IsLoopBack | QNetworkInterface::IsPointToPoint))
			continue;
		const auto entries = i.addressEntries();
		for (const QNetworkAddressEntry &entry : entries) {
			if (entry.ip().protocol() != QAbstractSocket::IPv4Protocol || !entry.ip().isPrivateUse())
				continue;
			own << entry.ip();
			const quint32 mask = entry.netmask().toIPv4Address() | 0xffffff00;
			const quint32 first = entry.ip().toIPv4Address() & mask;
			for (quint32 at = first + 1; at < (first | ~mask); ++at) {
				if (const QHostAddress address(at); !all.contains(address))
					all << address;
			}
		}
	}
	all.removeIf([&own](const QHostAddress &address) {
		return own.contains(address);
	});
	return all;
}

void Nearby::look(const QList<QHostAddress> &addresses, quint16 share, quint16 names)
{
	m_left = addresses;
	m_share = share;
	m_namePort = names;
	m_names->bind(QHostAddress::AnyIPv4);
	if (m_left.isEmpty())
		m_wait.start();
	for (int i = 0; i < AT_ONCE; ++i)
		next();
}

void Nearby::next()
{
	if (m_left.isEmpty())
		return;
	const QHostAddress address = m_left.takeFirst();
	auto *socket = new QTcpSocket(this);
	socket->setProxy(QNetworkProxy::NoProxy);
	auto *late = new QTimer(socket);
	late->setSingleShot(true);
	++m_asking;
	const auto end = [this, socket, late] {
		socket->disconnect(this);
		late->disconnect(this);
		socket->abort();
		socket->deleteLater();
		done();
	};
	connect(socket, &QTcpSocket::connected, this, [this, address, end] {
		Q_EMIT found(address.toString());
		m_names->writeDatagram(question(), address, m_namePort);
		end();
	});
	connect(socket, &QTcpSocket::errorOccurred, this, end, Qt::QueuedConnection);	// it can fail before connectToHost returns
	connect(late, &QTimer::timeout, this, end);
	late->start(1500ms);
	socket->connectToHost(address, m_share);
}

void Nearby::done()
{
	--m_asking;
	next();
	if (!m_asking)
		m_wait.start();
}

/** What "nbtstat -A" asks: every name that the computer goes by. */
QByteArray Nearby::question()
{
	return QByteArray::fromHex("56430000000100000000000020434b") + QByteArray(30, 'A') + QByteArray::fromHex("0000210001");
}

QString Nearby::name(const QByteArray &answer)
{
	const int count = answer.size() > NAMES ? static_cast<uchar>(answer.at(NAMES)) : 0;
	for (int i = 0; i < count; ++i) {
		const QByteArray entry = answer.mid(NAMES + 1 + i * NAME, NAME);
		if (entry.size() < NAME)
			break;
		if (entry.at(15) || entry.at(16) & 0x80)	// a service, or the name of a group
			continue;
		const QByteArray name = entry.left(15).trimmed();
		const bool plain = std::all_of(name.begin(), name.end(), [](char c) {
			return c > ' ' && c < 127;
		});
		return plain ? QString::fromLatin1(name) : QString();
	}
	return {};
}
