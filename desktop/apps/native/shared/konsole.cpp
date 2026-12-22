/* The plugin with the terminal: Konsole's own, in our window. */
#include "terminal.h"

#include <KParts/ReadOnlyPart>
#include <KPluginFactory>
#include <KPluginMetaData>
#include <QKeyEvent>
#include <QPointer>
#include <QVBoxLayout>
#include <kde_terminal_interface.h>

class Konsole : public Terminal
{
	Q_OBJECT
public:
	using Terminal::Terminal;

	~Konsole() override
	{
		if (m_part)	// that the shell ends now is no news for the window
			disconnect(m_part, nullptr, this, nullptr);
	}

	bool start(const QString &folder, std::function<void()> ended) override
	{
		auto *factory = KPluginFactory::loadFactory(KPluginMetaData(QStringLiteral("kf6/parts/konsolepart"))).plugin;
		m_part = factory ? factory->create<KParts::ReadOnlyPart>(this) : nullptr;
		m_terminal = qobject_cast<TerminalInterface *>(m_part.data());
		if (!m_terminal) {
			delete m_part;
			return false;
		}
		auto *layout = new QVBoxLayout(this);
		layout->setContentsMargins(0, 0, 0, 0);
		layout->addWidget(m_part->widget());
		setFocusProxy(m_part->widget());
		connect(m_part, &QObject::destroyed, this, ended);
		// Konsole has no public header for this signal
		connect(m_part, SIGNAL(overrideShortcut(QKeyEvent *, bool &)), this, SLOT(key(QKeyEvent *, bool &)));
		m_terminal->showShellInDir(folder);
		return true;
	}

	void follow(const QString &folder) override
	{
		const QString command = Terminal::command(folder);
		if (!m_part || command.isEmpty() || m_terminal->foregroundProcessId() != -1 || m_terminal->currentWorkingDirectory() == folder)
			return;
		// Ctrl+E and Ctrl+U come first: what someone began to type must not run together with this
		m_terminal->sendInput(QStringLiteral("\x05\x15") + command);
	}

	QString running() const override
	{
		return m_part && m_terminal->foregroundProcessId() != -1 ? m_terminal->foregroundProcessName() : QString();
	}

private Q_SLOTS:
	/** Keys with Ctrl belong to the shell while it has the focus: there, Ctrl+W deletes a word and closes no tab. */
	void key(QKeyEvent *event, bool &mine)
	{
		mine = event->modifiers() == Qt::ControlModifier && event->key() >= Qt::Key_A && event->key() <= Qt::Key_Z;
	}

private:
	QPointer<KParts::ReadOnlyPart> m_part;
	TerminalInterface *m_terminal = nullptr;
};

class KonsoleMaker : public QObject, public TerminalMaker
{
	Q_OBJECT
	Q_PLUGIN_METADATA(IID TERMINAL_MAKER)
	Q_INTERFACES(TerminalMaker)
public:
	Terminal *make(QWidget *parent) override
	{
		return new Konsole(parent);
	}
};

#include "konsole.moc"
