/* A terminal inside a window. It is a plugin, so that an app loads it only when someone opens one. */
#pragma once
#include <QWidget>
#include <functional>

class Terminal : public QWidget
{
public:
	using QWidget::QWidget;
	/** Start a shell in this folder. ended is called when the shell is closed. */
	virtual bool start(const QString &folder, std::function<void()> ended) = 0;
	/** Go to another folder, unless a program is running. */
	virtual void follow(const QString &folder) = 0;
	/** The name of the program that runs in it, if there is one besides the shell. */
	virtual QString running() const = 0;

	/** Null if the plugin or Konsole is not installed. */
	static Terminal *make(QWidget *parent);
	/** What to type to go to a folder. Empty if its name would do more than that. */
	static QString command(const QString &folder);
	/** Where the plugin is. */
	static QString plugin;
};

/** What the plugin has to offer. */
class TerminalMaker
{
public:
	virtual ~TerminalMaker() = default;
	virtual Terminal *make(QWidget *parent) = 0;
};
#define TERMINAL_MAKER "com.cazonet.valcon.TerminalMaker/1"
Q_DECLARE_INTERFACE(TerminalMaker, TERMINAL_MAKER)
