/* The password for saving a file of the system.
 *
 * KTextEditor asks for it too. But it waits only 25 seconds for the answer, as is usual on D-Bus, and
 * after that the right password does not save the text any more. Here the question waits until someone
 * answers. The answer then holds for KTextEditor's part as well, as com.cazonet.valcon.editor.policy
 * says, but only as long as this object lives. */
#pragma once
#include <QString>

class Rights
{
public:
	Rights() = default;
	~Rights();
	Q_DISABLE_COPY(Rights)
	/** Whether this file can be saved only with the rights of an administrator. */
	static bool needed(const QString &file);
	/** Ask, and come back with the answer. Until then the editor goes on, so nobody may close the text.
	 * Also true if there is nobody to ask: then KTextEditor says why the text cannot be saved. */
	bool ask();

private:
	QString m_given;
};
