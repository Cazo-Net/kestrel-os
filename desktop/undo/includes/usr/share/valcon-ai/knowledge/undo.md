# Undo an update
Keywords: undo update upgrade back rollback roll revert restore broken broke break start boot menu snapshot earlier previous old older version system package program profile
An installed Valcon keeps the system as it was before every update, installation and removal, and can go back to it. Programs and settings in /etc go back. Home folders, accounts, passwords, Wi-Fi and VPN connections, the firewall and folders that the user made stay as they are now.
- The user opens Valcon Settings, Security, Updates, presses Go back beside the update, and restarts the computer. In a terminal, sudo valcon-undo back does the same for the last change. valcon-undo list shows the earlier ones, each with a number for sudo valcon-undo back NUMBER. The assistant cannot do this.
- When Valcon no longer starts: restart it. The boot menu then stays open for 30 seconds: choose "Valcon did not start? Undo an update". If the menu does not show, tap F4 from the moment the computer is switched on.
- An undone update stays away until a newer version arrives. sudo valcon-undo allow lets it install again.
- After going back from a new main version of Firefox, Firefox says that the profile was used with a newer version and offers an empty one. To go on with the old one: quit Firefox, back up, then run firefox-esr --allow-downgrade once. Mozilla warns that this can damage bookmarks and history.
- It does not work in the live session. It is not a backup: the earlier systems are on the same disk.
