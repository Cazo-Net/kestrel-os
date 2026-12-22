# Undo an update
Keywords: undo update upgrade back rollback roll revert restore broken broke break start boot menu snapshot earlier previous old version system package program
An installed Valcon keeps the system as it was before every update, installation and removal, and can go back to it. Programs and settings in /etc go back. Home folders, accounts, passwords, Wi-Fi and VPN connections stay as they are now.
- The user runs in a terminal: sudo valcon-undo back, then restarts the computer. That undoes the last change. valcon-undo list shows the earlier ones, each with a number for sudo valcon-undo back NUMBER. The assistant cannot do this.
- When Valcon no longer starts: restart it. The boot menu then stays open for 30 seconds: choose "Valcon did not start? Undo an update". If the menu does not show, press Esc right after the computer's own logo.
- An undone update stays away until a newer version arrives. sudo valcon-undo allow lets it install again.
- It does not work in the live session. It is not a backup: the earlier systems are on the same disk.
