## My Windows shortcuts do something else here
Keywords: windows key, win key, win+r run, win+i, win+e, win+d, win+l, win+v, win+shift+s, snipping tool, task manager, ctrl alt del, hotkeys, same shortcuts as windows, shortcuts from windows
Many are the same. The Windows key is called Meta here.
- Same as in Windows: Meta+E files, Meta+D desktop, Meta+L lock, Meta+V clipboard, Meta+Shift+S screenshot, Alt+Tab, Alt+F4.
- Different: Meta+R opens Recon, not Run. Use Meta+Space to start something. Meta+I opens Inspector. Settings are Meta+Shift+X.
- Instead of the Task Manager: Meta+Esc opens Monitor.
Meta+/ lists all keys. Change desktop shortcuts, on the same page, changes them.

## Where is the Control Panel or the taskbar from Windows?
Keywords: control panel, windows settings, taskbar, start button, start menu, system tray, notification area, where is, coming from windows, switch from windows, find settings
The Control Panel is Valcon Settings: press Meta+Shift+X (Meta is the Windows key), then type what you look for.
- Start menu: the Meta key, or the falcon at the left end of the bar.
- Taskbar: the bar at the bottom has your apps on the left and the clock in the middle.
- Sound, network and power: at the right end of the bar. Meta+X opens a quick panel with volume, brightness and Wi-Fi.
- Task Manager: Meta+Esc.

## Can I move the bar to another side?
Keywords: move bar, move panel, move dock, taskbar left, taskbar on the side, taskbar position, hide bar, remove bar, panel position, autohide taskbar, taskbar on top, top bar
Yes, to the left or the right side, and back to the bottom. Valcon's settings can't put it at the top.
- Move it: Valcon Customize (Meta+C), Bar. In a terminal: `valcon-desktop dock left`, `right` or `bottom`.
- Hide it: the same page, "Only at the edge". It shows when the pointer touches that edge.
- Change what is in it: right-click it and choose Show Panel Configuration.

## The bar disappears. How do I keep it visible?
Keywords: bar hides, dock hides, bar gone, dock gone, bar vanishes, keep bar, always show bar, taskbar disappears, taskbar hidden, pin the bar, always on top, autohide off
Move the pointer to that edge of the screen and it comes back.
To keep it, open Valcon Customize (Meta+C), Bar, and choose Always under "When it shows". Windows then leave room for it. In a terminal: `valcon-desktop dock-hiding none`.
If it doesn't come back at all, `valcon-desktop reset` brings the whole bar again, with the rest of the look that Valcon came with.

## Add or remove an app in the bar
Keywords: pin to taskbar, unpin, add icon to bar, add icon to dock, remove icon from bar, favourite apps, favorites, quick launch, keep in bar, shortcut in taskbar, add app to taskbar
Right-click an app in the Start menu, or its icon in the bar while it is open, and choose "Keep in the bar". To take it away, right-click it in the bar and choose "Remove from the bar". The app stays installed.
To put it on the first page of the Start menu instead, right-click it there and choose "Pin to the Start menu".

## Can I have icons on the desktop?
Keywords: desktop icons, shortcut on desktop, desktop shortcut, put app on desktop, icon on desktop, create shortcut, remove icon, delete desktop icon, link, add icon to home screen
Yes. Open the Start menu, right-click an app and choose "Add to the desktop", or drag it there. A double-click opens it. You can move the icon by dragging.
To remove it, select the icon and press Delete. That deletes only the icon of the app, not the app. Be careful with your own files on the desktop: there, Delete removes the file itself.

## Can I use my own picture as wallpaper?
Keywords: change background, own photo, custom wallpaper, desktop picture, background image, set wallpaper, slideshow, slide show, plain colour, lock screen picture, wallpapper
Yes. Right-click the desktop, choose "Wallpaper…", then "Add your own picture". JPEG, PNG and WebP always work. Valcon keeps a copy, so you may delete the original. The picture also shows on the lock screen, and it stays when you change the theme. "From the theme" on the same page lets it change with the theme again.
For a slide show or a plain color: Valcon Customize (Meta+C), More, Wallpaper. In a terminal: `valcon-desktop wallpaper ~/Pictures/holiday.jpg`.

## What does Reset in Valcon Customize delete?
Keywords: reset desktop, restore default look, back to default, undo changes, factory reset, messed up desktop, default settings, start over, is reset safe, does reset delete my files
No files. It brings back the first theme, wallpaper, colors, terminal, windows, four workspaces and the bar, and turns Performance mode off. Your files, pictures and desktop shortcuts stay. What you set for the terminal, its shortcuts too, is lost.
Open Valcon Customize (Meta+C), More, "Back to Valcon's own look", Reset. Or run `valcon-desktop reset`. This is not a factory reset of the computer.

## How do I stop windows from filling the screen by themselves?
Keywords: tiling off, windows resize themselves, windows side by side, normal windows, floating windows, overlap windows, like windows 11, snap off, annoying window layout, window size changes
Press Meta+T (Meta is the Windows key). Then windows float: each one has its own place and size, as in Windows. Meta+T again brings the snapping back.
- For one window only: Meta+Shift+F.
- With the mouse: Valcon Customize (Meta+C), Windows, Float.
- Only the gaps bother you? On the same page, set "Space between snapped windows" to 0.

## My window is gone. Is it on another workspace?
Keywords: lost window, window disappeared, workspaces, virtual desktops, multiple desktops, second desktop, move window to other desktop, switch desktop, workspace number, more desktops
Probably. Each workspace holds windows of its own, and Meta+1 to Meta+4 change between them. Your apps still run there.
- See all open windows: Meta+W. Go through them: Alt+Tab.
- Send a window to workspace 2: Meta+Ctrl+2. Or right-click it in the bar, "Move to desk".
- Have 1 to 10 workspaces: Valcon Customize (Meta+C), Windows, Workspaces. With 1, no window can hide on another.

## The screen went wrong after I changed the resolution
Keywords: wrong resolution, black screen after change, out of range, screen settings, revert resolution, undo display change, refresh rate, hz, 144hz, monitor no signal
Don't press anything and wait 15 seconds: the old settings return by themselves. They stay only if you press Keep.
You find them in Valcon Settings (Meta+Shift+X), Desktop and screen, Screen: Resolution, Refresh rate and Size of everything. When you choose a resolution, Valcon takes the highest rate for it, so look at Refresh rate afterwards.

## Set up two monitors
Keywords: second monitor, dual screen, extend display, external screen, hdmi, main monitor, primary display, arrange screens, laptop and monitor, turn off laptop screen, wrong monitor
Plug it in, then open Valcon Settings (Meta+Shift+X), Desktop and screen, Screen. Each display has a group of its own there.
- "Use this screen" turns one on or off, for example the one of the laptop. The last one can't be turned off.
- "Main screen" is the one with the bar.
- Their order: turn on "Advanced settings" at the bottom left, then "Arrange several screens, HDR and color range".
Is the pointer leaving at the wrong side? Then the order is wrong.

## Make only the text larger
Keywords: bigger text, larger font, small letters, can't read, text size, font size, zoom, everything too small, scale 125, dpi, terminal font, change font
Valcon Settings (Meta+Shift+X), System, Accessibility, Text size: from Small to Huge.
- Everything larger, pictures and buttons too: Desktop and screen, Screen, "Size of everything".
- Only the terminal: Ctrl and + for now. For always, Valcon Customize (Meta+C), Terminal, "Size of the text".
- Another font: Valcon Customize, More, Fonts.
- A part of the screen for a moment: Meta and + zooms in. This needs 3D graphics.

## The screen is yellow or orange
Keywords: yellow screen, orange tint, warm colors, red screen, blue light filter, night light off, night mode, eye protection, f.lux, colours look wrong, colors wrong at night
That is probably the night light, which makes colors warmer. Press Meta+X and click Night light to turn it off.
To choose when it runs: Valcon Settings (Meta+Shift+X), Desktop and screen, Screen, Night light: off, at set times, always on, or from sunset to sunrise. Warmth sets how strong it is.
If everything is gray or has odd colors, look at System, Accessibility, Color filter.

## How do I add another keyboard language?
Keywords: keyboard layout, change keyboard, german keyboard, qwertz, azerty, arabic, russian, switch language keys, alt shift, second keyboard, wrong keyboard, add language, y and z swapped
Valcon Settings (Meta+Shift+X), Devices, Keyboard, "Add a layout". Alt+Shift then changes between the two, or click the short name in the bar. "Switch layouts with" offers other keys.
- "Use first" makes a layout the one that is used after login. "Remove" takes one away.
- Four layouts are the most.
- With Arabic or Russian, keep a US layout too: user names, passwords and commands need its letters.

## Change the language of Valcon
Keywords: change language, system language, deutsch, español, français, italiano, translate, display language, english to german, language pack, firefox language, ui language, german, french, spanish, italian, menus, words on the screen
Valcon Settings (Meta+Shift+X), System, Time and language, Language. Then log out and in again.
Valcon's own apps, such as Settings, stay in English. KDE's programs, dates and numbers change. Firefox and the spelling need a download, which can take a few minutes, and Firefox shows the language from its second start on.
This doesn't change the keyboard: do that under Devices, Keyboard. Only want other dates or units? Turn on Advanced settings, then "Other languages, numbers, money, paper size and units".

## How do I keep the computer from going to sleep?
Keywords: disable sleep, never sleep, stay awake, screen turns off, keep screen on, standby, screensaver, long download, computer sleeps during download, caffeine, suspend off, screen goes black, goes dark, blank, after a few minutes, turns black, idle, timeout
Valcon Settings (Meta+Shift+X), Power, Power and battery. Set "Sleep after" and "Turn off the screen after" to Never. "When plugged in" and "On battery" are set apart. Without a change, a computer that is plugged in turns off the screen after 10 minutes and sleeps after 15.
For one long job in a terminal, put `valcon-quiet` in front of the command: the computer doesn't go to sleep by itself until it ends. Games and heavy scans do that already.

## Is it safe to never lock the screen?
Keywords: lock screen off, disable lock screen, password every time, stop asking password, screen locks too fast, lock after, auto lock, turn off screen lock, annoying lock, never lock
Not where others can reach the computer: whoever sits down has your files and open accounts. It locks after 5 minutes without use. A longer time is often enough.
Valcon Settings (Meta+Shift+X), Security, Protection, "Lock the screen after": 1 to 30 minutes, or Never. Never asks for your password first. While security mode is on, it decides the time, and you can't change it here. Meta+L locks at once.

## Can I log in without a password?
Keywords: automatic login, autologin, skip password, no password at start, log in automatically, remove password, sign in automatically, login screen off, pin, fingerprint login, without typing a password, every time, stop asking at login, no login, login, without password, passwordless, auto login, turn off password
Yes, but then anyone who turns the computer on gets into your account. Don't do this on a laptop, or with files of a client.
In Valcon Settings (Meta+Shift+X), turn on "Advanced settings" at the bottom left, then open Security, Users, "Login screen and automatic login".
A finger can unlock the screen, where there is a reader, but not log you in.

## What happens when I close the laptop lid?
Keywords: close lid, lid closed, laptop lid, keep running with lid closed, power button action, clamshell, sleep on lid close, laptop sleeps when closed, shut lid, external monitor lid closed
The computer goes to sleep, if it can. Work that you didn't save stays open, but is lost if the battery runs empty, so save first.
To change it, open Valcon Settings (Meta+Shift+X), turn on "Advanced settings" at the bottom left, then Power, Power and battery, "When the lid closes". Choose Do nothing, Lock the screen, Shut down or another action, for "When plugged in" and "On battery" each. "When the power button is pressed" is beside it.

## Sleep or hibernate is missing or doesn't work
Keywords: hibernate missing, no sleep button, suspend not working, sleep greyed out, hibernation, suspend to disk, secure boot hibernate, virtual machine sleep
Save your work before you try it: hibernate was only tried in virtual machines, and a graphics driver can wake up with a black screen.
- Hibernate is off at first. Turn on "Advanced settings", then Power, Power and battery, Hibernate. It needs an installed Valcon and Secure Boot off. It takes as much disk as you have memory, and 3 GB more.
- On a disk without encryption, whoever has the disk could read what was open.
- Some VMware machines can't sleep at all. Use VMware's own Suspend.

## Make the battery last longer
Keywords: battery life, battery drains fast, save battery, power saver, charge limit, stop charging at 80, battery health, energy saving, laptop hot, battery wear
Press Meta+X and click Power mode until it says "Saves power". In Valcon Settings, Power, you can also set shorter times for "Turn off the screen after" and "Sleep after", and see under Energy use what works hardest and how worn the battery is.
To stop charging at 80 %, for example, turn on "Advanced settings", then Power and battery, "Every power option, with charge limit". Only some laptops allow a limit. None has been tried yet.

## Sound comes out of the wrong speakers
Keywords: wrong output, headphones no sound, hdmi sound, sound from monitor, switch speakers, change audio device, output device, one app too loud, app volume, volume mixer, sound mixer
Valcon Settings (Meta+Shift+X), Sound, Sound: choose the right one beside Speakers, then "Play a sound" to test it.
- Volume mixer: under Programs, each program has its own volume, but only while it plays something.
- Still too quiet? With "Advanced settings" on, "Allow more than 100 %" makes it louder, but it can distort.
- Nothing at all? Press "Fix it" at the end of the page.

## Turn notifications off for a while
Keywords: do not disturb, stop popups, mute notifications, silence messages, notification sound off, focus mode, presentation, missed notification, old notifications, bell, one app notifications
Press Meta+X and click "Do not disturb". It stays on until you turn it off. Nothing is lost: messages wait behind the bell in the bar.
- For 1 hour, 4 hours or until tomorrow: Valcon Settings, Sound, Notifications.
- Only the sounds: Sound, "Notification sounds".
- One program only: with "Advanced settings" on, "Notifications of each program".
Urgent ones, such as an empty battery, still appear.

## My Bluetooth headphones don't connect
Keywords: bluetooth headphones, airpods, earbuds, headset, pair device, pairing mode, bluetooth not working, can't find device, connect bluetooth, bluetooth mouse, blutooth
Put them in pairing mode first. Then open Valcon Settings (Meta+Shift+X), Network, Bluetooth, turn it on and press "Add device".
- They are in the list but silent: press Connect, then choose them in Sound, Speakers.
- They did work before: press Remove, and add them again. Or press "Fix it" at the end of the page.
- "Turned off by security mode": security mode stops Bluetooth. Turn that off first.
- "This computer has no Bluetooth, or its driver is missing": only a Bluetooth adapter helps.

## How do I add a printer?
Keywords: install printer, printer driver, wifi printer, network printer, usb printer, printer offline, hp printer, canon, epson, brother, printer ip address, test page, scan document, scanner, printer not found, printer missing, no printer, not detected
With a cable: plug it in, and it appears by itself. On the network: Valcon Settings (Meta+Shift+X), Devices, Printers and scanners, turn on "Look for printers on the network". It can take a minute.
- Not found? "Add a printer by its address". The printer's own menu shows the address, such as 192.168.1.20.
- An older one that needs a driver: "Older printers and options".
- Then press "Test page".
Some printers have no free driver and don't work. Security mode turns printing off.

## Give another person their own account
Keywords: add user, new account, second user, family, child account, profile picture, change my name, guest, administrator, switch user, user accounts, kid, son, daughter, children, wife, husband, own account, without admin rights, standard user, limited account, parental
Yes. Valcon Settings (Meta+Shift+X), Security, Users, "Change accounts", Open. There you add a person, or change a name, picture or password. The list shows who is an administrator and who has a standard account.
Don't make everyone an administrator: an administrator can change the whole computer. To change between people, lock the screen with Meta+L and choose "Switch User". Your look and shortcuts count for your account only.

## Can I see what I copied before?
Keywords: clipboard history, copy paste history, win+v, old clipboard, copied text gone, clear clipboard, clipboard manager, passwords in clipboard, clipboard after restart, paste older text
Yes: Meta+V shows everything you copied lately. Click an entry to use it again.
Careful with passwords: the list is kept after a restart, passwords too. To stop that, open Valcon Settings (Meta+Shift+X), turn on "Advanced settings" at the bottom left, then Security, Protection, and turn off "Clipboard after a restart". Text that you copy from Valcon Vault is left out of the list.

## Make the terminal look like a normal one
Keywords: terminal prompt, user@host, bash prompt, terminal colors, transparent terminal, falcon in terminal, remove greeting, terminal shortcuts, copy paste terminal, ctrl+c terminal, history lines, neofetch
`valcon-terminal prompt classic` brings back the usual `user@computer:folder$`. `valcon-terminal greeting off` removes the falcon, and `valcon-terminal run-times off` the times of commands. They count in terminals that you open from then on.
Colors, font and transparency: Valcon Customize (Meta+C), Terminal. `valcon-terminal reset` undoes all of it.
To copy, press Ctrl+Shift+C, not Ctrl+C: that stops the running program. Ctrl+Shift+V pastes.

## See the welcome tour again, or stop it
Keywords: welcome tour, tutorial, introduction, first steps, how to start, beginner, skip tour, tour again, welcome screen every time, getting started, tour keeps opening
Open the Start menu, type `tour` and press Enter. Or run `valcon-welcome`. You can leave it at any time with "Skip the tour". Themes that you clicked in it stay.
It opens by itself only once for each user. If it comes at every start, Valcon runs without being installed and forgets everything at shutdown, your files too. Install it, or set up Valcon Storage on the USB stick.

## What is Valcon?
Keywords: valcon os about operating system linux distribution distro kind of system who makes, who made it, company, maker, developer, who is behind
A desktop system for gaming, for penetration testing and bug bounty work with permission, and for daily work. CAZO NET makes it. It is built on Debian 13 with the KDE Plasma desktop, it is free, and its code is open. It is still an early version: Valcon Settings, About Valcon shows the one you have.

## What is Valcon Storage?
Keywords: usb stick live keep files settings persistent persistence passphrase storage app
It keeps your files, settings, networks and added apps on the USB stick that you start Valcon from, encrypted. Without it, a Valcon that isn't installed forgets everything at shutdown. Open Valcon Storage from the Start menu, choose a passphrase, and type it at the next start. If you forget the passphrase, those files are lost.

## What is Valcon Privacy?
Keywords: shield bar vpn wireguard openvpn block tor private browser privacy app
The window behind the shield in the bar. It turns your VPN on or off and shows whether all traffic really goes through it, can block everything outside the VPN, and opens a private browser over Tor. Everything is off until you turn it on. None of it makes you anonymous.

## What is Valcon Security?
Keywords: security mode app strict firewall one click protection stricter
The window of security mode: one click for days in a network that nobody trusts, and one click back. It makes the firewall strict, keeps new USB devices off, locks the screen after 2 minutes, stops Bluetooth and sharing, and closes Firefox off from your files. You can leave out any part, and the window shows which parts really work.
