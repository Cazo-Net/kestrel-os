# The command valcon
Keywords: command terminal powershell administrator admin root sudo status control
In a terminal (Meta+Return), `valcon` alone lists all it can do. `valcon help WORD` says more about one word.
- `valcon status`: updates, free space, firewall, and what needs the user.
- `valcon update`: install all updates. `valcon undo`: go back to how the system was before an update.
- `valcon install gimp`, `valcon remove gimp`: an app.
- `valcon security on`: security mode.
- `valcon admin`: a terminal as administrator, also "Administrator Terminal" in the Start menu.
- `valcon install powershell`: Microsoft's PowerShell. Nothing in Valcon needs it.
It runs as the user, and asks for the password only for an action that needs an administrator.
