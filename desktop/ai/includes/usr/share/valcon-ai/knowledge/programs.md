# Programs from a website, for Windows or for Linux
Keywords: exe msi appimage deb rpm downloaded download website file run open setup installer wine android apk mac dmg office word adobe photoshop
Double-click the file in Valcon Files. Valcon Store shows the same app from its own list first, if it has it, and then the ways to use the file.
- .exe and .msi: "Run it" runs it behind a seal, apart from the user's files. It sees only the folder Windows in the home folder. The first time, Windows support is downloaded.
- AppImage: "Run it" runs it behind a seal. It sees only the folder Apps in the home folder. "Run it with your files" gives it everything the user can reach.
- .deb: "Install this file" asks for the password. A package can change everything on the computer, so only from a maker the user trusts.
- .rpm, snap, and programs for a Mac, Android or an iPhone do not run here. The store looks for an app that does the same.
- Programs that run are in the Start menu, and in the store under My apps, where you remove them.
- Drivers for Windows, the newest Microsoft Office and Adobe's programs do not work. LibreOffice, from the store, opens Word and Excel files. A game with strict protection against cheating may not run: Valcon Gaming says so.
To ask in a terminal what a file is and what would open it: valcon-open --explain FILE
A program that lies in a client's folder (home, work or inbox) opens only in that client's workspace, in Client mode. To use it outside, copy it out first.
