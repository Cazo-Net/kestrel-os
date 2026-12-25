## How do I delete a user account?
Keywords: remove user, delete account, remove person, old account, delete profile, erase user, kid moved out, get rid of an account, second user, other user
You need an administrator's password, and that person must be logged out. Think first about their files: "Delete files" deletes the whole home folder with documents, pictures and settings, and nobody can bring them back. "Keep files" removes only the account.
- Open Valcon Settings (Meta+Shift+X), Security, Users, and press Open beside "Change accounts".
- Choose the person and press "Delete User…", then "Keep files" or "Delete files".
You can't delete the account that you are using now. The separate account for games has its own way: `sudo valcon-gaming remove`.

## How do I change my login password?
Keywords: new password, change password, passwd, account password, sudo password, user password, different password, pasword, set password, weak password, reset my password
Open Valcon Settings (Meta+Shift+X), Security, Users, and press Open beside "Change accounts". Choose your name, then "Change Password". In a terminal, `passwd` does the same: it asks for the old password, then twice for the new one.
- `sudo` and the lock screen take the new password too.
- If KDE offers to change the password of your wallet as well, do it. Otherwise it asks for the old one later.
- The password of an encrypted disk is a separate one and stays as it was.
You need to know the present password, or an administrator has to help.

## Where do I see my saved Wi-Fi password?
Keywords: show wifi password, forgot wifi password, view wlan password, wireless key, network key, share wifi with a guest, qr code, what is my wifi password, find password, wi-fi
In the details of the connection. Open Valcon Settings (Meta+Shift+X), Network, Internet, and turn on "Advanced settings" at the bottom left. Under "More options", press Open beside "All details of every connection". Choose the network, then its Wi-Fi security page, and click the eye beside the password.
In a terminal, `sudo nmcli device wifi show-password` prints it for the network in use, with a QR code that a phone can scan. That can fail if the password is kept in KDE's wallet.
Never connected here? Then look on the label of your router.

## How do I change the Wi-Fi password?
Keywords: new wifi password, change wlan password, router password, wrong wifi password saved, forget network, wifi password changed, update password, wireless key, wi-fi, reconnect
The password belongs to the router, so you change it there. Open the router's address in a browser and sign in. You find the address in Valcon Settings, Network, Internet, with "Advanced settings" on: under Addresses, the line Router.
Did the password change already, and Valcon still uses the old one?
- Open Valcon Settings (Meta+Shift+X), Network, Internet.
- Press Forget beside the network. This deletes the old password from this computer.
- Press Connect and type the new one.
All your other devices need the new password too.

## Can I undo a change that I made in the settings?
Keywords: revert setting, wrong setting, put settings back, restore old settings, changed something by mistake, messed up settings, default settings, go back, settings broken
Not with one button: Valcon Settings has no undo, so change it back on the same page. Its search finds the page again.
- Resolution: wait 15 seconds without pressing anything, and the old one returns.
- Look and bar: Valcon Customize (Meta+C), More, "Back to Valcon's own look", Reset. This also undoes your other changes to the look.
- Settings for the whole computer in `/etc`: "Go back" in Security, Updates. It also takes back programs and updates since then, so use it only if nothing else helps.
- Settings of an app: Valcon Backup can bring back its folder in `.config`, if you have a backup.

## How do I copy my photos to a USB stick?
Keywords: back up photos, backup pictures, save photos on usb, copy files to stick, external drive, flash drive, thumb drive, images, videos, move photos, put pictures on usb
Copy them in Valcon Files:
- Plug in the stick and open Valcon Files (Meta+E).
- Open `Pictures`, choose the photos, and press Ctrl+C. Ctrl+A chooses all.
- Click the stick at the side and press Ctrl+V.
- When it is done, open Valcon Settings, Devices, Storage, and press Eject beside the stick. Pull it out only then.
You don't have to format the stick: that would delete what is on it. Sticks fail and get lost, so don't make it your only copy. Valcon Backup can copy your whole home folder to a USB disk every day, encrypted. Windows can't read those backups.

## What is my IP address, here and on the internet?
Keywords: ip adress, local ip, public ip, external ip, my ip, find ip, show ip, ipconfig, ifconfig, network address, router address, mac address, whats my ip
There are two. The one in your own network: Valcon Settings (Meta+Shift+X), Network, Internet, turn on "Advanced settings" at the bottom left, and look at Addresses. It shows IPv4, IPv6, the router and the hardware address (MAC). In a terminal: `ip -br a`.
The public one, which websites see, is usually the router's. `curl https://ifconfig.me` prints it. This asks a server on the internet, which sees the address too. With a VPN on, you get the VPN's address instead.

## How do I hide my IP address?
Keywords: hide ip, change ip, mask ip, fake ip, other country, vpn, tor, private, anonymous browsing, websites see my address, conceal, free vpn
With a VPN, or with the private browser. Websites then see another address, but neither makes you anonymous.
- VPN: click the shield in the bar. "Add a VPN…" takes the WireGuard or OpenVPN file of your provider. "Get a free VPN…" leads you through one from Proton, where you make an account. Then press "Turn on".
- Only for browsing: "Open private browser" in the same window goes through Tor. Your other programs don't.
The VPN's owner sees your real address. Websites know you as soon as you sign in.

## How do I set a fixed IP address?
Keywords: static ip, fixed ip, manual ip, same ip always, dhcp off, reserve address, set ip, ipv4 manual, gateway, netmask, server at home, permanent address
Best in your router: let it always give this computer the same address. Then nothing changes here. To set it in Valcon instead:
- Valcon Settings (Meta+Shift+X), Network, Internet. Turn on "Advanced settings", then press Open beside "All details of every connection".
- Choose the connection, then IPv4, and set Method to Manual.
- Press Add. Type a free address, the netmask (at home mostly 255.255.255.0) and the router as gateway. Type a DNS server too, often the router again. Save it.
- Disconnect, and connect again.
An address that another device has makes trouble for both. Method "Automatic" undoes it.

## Do my settings stay when I remove an app?
Keywords: uninstall but keep settings, keep data, remove program keep settings, reinstall app, app data, delete settings too, leftovers, config files, without losing my settings
It depends on where the app comes from.
- Programs for Windows and AppImages: no. Remove deletes what they keep in their own space, so copy your files out first.
- Apps from Flathub: yes. Their data stays in `~/.var/app`, and the app finds it again after you install it.
- Apps from Debian: yes, in hidden folders of your home folder, mostly in `~/.config`. `sudo apt purge NAME` also removes the settings for the whole computer, but not those.
To see hidden folders in Valcon Files, press Ctrl+H. If you delete such a folder, the settings of that app are gone for good.

## Is it safe to delete the cache folder?
Keywords: clear cache, .cache, temp files, temporary files, thumbnails, delete temp, clean up, junk, free space, cache folder big, apt cache, ccleaner
Yes for `.cache` in your home folder: normally it holds only copies that programs make again. Close your programs first. Afterwards they start more slowly once, and the next backup takes longer. Don't delete the folders beside it, such as `.config`, `.local` or `.mozilla`: they hold your settings, data and passwords.
Leave `/var/cache` alone, and use buttons instead: Valcon Settings (Meta+Shift+X), Devices, Storage, with "Advanced settings" on. There, press Clear beside "Small previews of pictures" and "Downloaded update files". Neither deletes files of yours.

## How do I type accents like é, ñ or ü?
Keywords: accent, umlaut, special characters, special letters, foreign letters, e with accent, spanish n, cedilla, compose key, dead keys, altgr, alt codes, symbols, euro sign
With another keyboard layout, or with a Compose key. Alt codes from Windows don't work here.
- Layout: Valcon Settings (Meta+Shift+X), Devices, Keyboard, "Add a layout", "English (intl., with AltGr dead keys)". The right Alt key and E then give é, with N ñ. Alt+Shift changes between the layouts.
- Compose key: turn on "Advanced settings", then "All keyboard options", "Key Bindings", "Position of Compose key", and choose a key. Press it, then `'` and `e` for é, `"` and `u` for ü, `~` and `n` for ñ.
For one letter only, copy it from a web page.

## How do I set up my email?
Keywords: e-mail, mail program, mail app, outlook, gmail, thunderbird, add mail account, inbox, imap, read mail, send mail, email client, hotmail, set up mail
No mail program is included. You have two ways:
- In the browser: open the page of your mail provider, such as Gmail or Outlook, and sign in. Nothing to set up.
- With a program: get Thunderbird in Valcon Store. At its first start, type your name, address and password. It knows the servers of most providers. For Gmail and Outlook, their own sign-in page opens.
What opens when you click an email address: Valcon Settings (Meta+Shift+X), System, Apps, "Default programs", Email. There you can also choose "Gmail, in the browser".

## Which browser does Valcon have, and can I change it?
Keywords: default browser, change browser, standard browser, firefox, chrome, chromium, brave, edge, install browser, web browser, internet browser, internet explorer, open links with
Firefox, in Debian's long-term version (ESR). Meta+B opens the default browser. Others, such as Chrome or Brave, are in Valcon Store.
To make another one the default, install it first. Then open Valcon Settings (Meta+Shift+X), System, Apps, and choose it under "Default programs", beside "Web browser". Links from other programs and Meta+B open it from then on. Accounts made before this change keep Meta+B on Firefox.
Bookmarks and passwords don't move by themselves: use the import function of the new browser. Security mode protects only Firefox, not other browsers.

## My browser passwords are gone after a new installation
Keywords: saved passwords lost, logins gone, lost logins, after reinstall, reinstalled, recover passwords, browser empty, sync, history lost
A new installation with "Erase disk" deletes them with everything else. You get them back only in one of these ways:
- Firefox: sign in to the sync account that you used before, if you had one.
- Valcon Backup: close Firefox. Choose "Restore files", the newest backup, the folder `.mozilla` in your home folder, and "Put back in place". This brings back all that Firefox kept.
- Another device where they are still saved.
Without one of these, nobody can bring them back. Use "Forgot password" on each website. A backup or sync protects you next time.

## How do I restart the computer or turn it off?
Keywords: reboot, restart, shut down, shutdown, power off, turn off computer, log out, sign out, switch off, power button, where is shut down, start again
Save your work, then open the Start menu with the Meta key (the Windows key). At its bottom are Lock, Sleep, Restart and Shut down. To log out, click the power sign at the right end of the bar: it asks whether to log out, restart or shut down. In a terminal: `systemctl reboot`, or `systemctl poweroff`.
If nothing reacts, wait a minute, then press Ctrl+Alt+F3, log in and type `systemctl reboot`. Only if that fails too, hold the power button until the computer is off. What you didn't save is lost then.

## What is the difference between sleep and hibernate?
Keywords: standby, suspend, hibernation, sleep vs hibernate, suspend to disk, suspend to ram, which is better, save battery, close lid, shut down or sleep
Sleep keeps your open work in memory. It wakes up in seconds, but needs a little power. If the battery runs empty, unsaved work is lost.
Hibernate writes your open work to the disk and turns the computer off. It needs no power, and a start takes longer. Then everything is open as before.
Use sleep for a break, and hibernate for days without a charger. Hibernate is off at first: Valcon Settings, Power, Power and battery, with "Advanced settings" on. It needs an installed Valcon and Secure Boot off. Save important work before both.

## My laptop doesn't wake up from sleep
Keywords: wont wake up, stays black after sleep, black screen after suspend, sleep problem, stuck in sleep, doesnt turn on after closing lid, freezes after sleep, resume, wake
Press a key, then the power button once, and wait half a minute. Still black? Press Ctrl+Alt+F3. If a text screen opens, log in and type `systemctl reboot`. Otherwise hold the power button until the computer is off. What you didn't save is lost then.
If it happens again:
- Install all updates, and look in the app Graphics if your card needs a driver. The driver is often the reason.
- Try "Valcon OS with the older Linux" in the start menu (F4).
- Until it works, avoid sleep: Valcon Settings, Power, "Sleep after" Never. With "Advanced settings" on, set "When the lid closes" to "Lock the screen".

## How do I encrypt a USB stick?
Keywords: password on usb stick, protect usb, lock usb stick, encrypted stick, luks usb, bitlocker to go, secure flash drive, veracrypt, external drive password, encrypt external disk
This deletes everything on the stick, so copy its files away first. Windows can't read it afterwards.
- Valcon Settings, Devices, Storage, "Advanced settings" on, Open beside "Partitions and formatting".
- Choose the stick at the side. Look at its name and size twice. Unmount and delete its partition, then choose New.
- Take ext4, tick "Encrypt with LUKS", type a password, and set Permissions to Everyone. Then Apply.
Valcon asks for the password when you open the stick. If you forget it, the files are lost.
For Windows too, or without deleting: pack the files with a password, `7z a -p -mhe=on safe.7z FOLDER`. 7-Zip opens that.

## Does Valcon have a phone number or email for support?
Keywords: support, help desk, contact, hotline, call someone, customer service, technical support, get help, ask a person, talk to a human, report a problem, forum
No, there is no phone support. Ask on GitHub, at `github.com/Cazo-Net/valcon-os`, under Issues. Everyone can read it, so leave out names, addresses, networks and passwords.
Say what you did, what you expected and what you saw. This helps:
- Valcon Settings (Meta+Shift+X), System, About Valcon, "Copy these details".
- "Make a report" on the same page writes the errors of the last seven days into a file. Read it before you send it.
The guide is at `valcon.cazonet.org/docs`. Someone who calls you and says they are Valcon's support is a fraud: don't let them in.

## How much does Valcon cost?
Keywords: price, free, pay, payment, subscription, licence, license, trial, first year, monthly, yearly, fee, buy, is it free, activation key, expire, money
Nothing. Valcon is free software under the GPL 3.0, also after the first year. There is no trial time, no subscription and no key to activate, and it needs no account. You may install it on as many computers as you like, and pass it on. It comes without any warranty.
Things that others sell still cost money, such as games in Steam, some apps, or a paid VPN. If a website asks you for money to download Valcon, leave it.

## Does my scanner work with Valcon?
Keywords: canon scanner, scan document, scan page, epson scanner, hp scanner, brother, all in one, multifunction printer, scanner not found, scanner driver, sane, scan to pdf, scaner
Many do, but nobody can promise it for a model: no real scanner has been tried with Valcon yet. Newer ones on USB or in the network mostly need no driver. Some older ones, also from Canon, need a driver that only exists for Windows.
To try it, plug it in, or turn on "Look for printers on the network" in Valcon Settings, Devices, Printers and scanners. Then press Open beside "Scan a page".
- `scanimage -L` in a terminal lists what Valcon finds.
- `sane-project.org` lists which models work.
- Security mode keeps new USB devices off.

## Can I install Valcon on a Chromebook?
Keywords: chrome os, chromeos, google laptop, chromebook linux, arm laptop, replace chrome os, acer chromebook, old chromebook, chrome book
Not easily, and nobody has tried it yet. Many Chromebooks have an ARM processor, and Valcon can't run on those. One with an Intel or AMD processor normally refuses to start another system from a stick. You would have to turn on its developer mode, which deletes the files on it, and replace its firmware. If that goes wrong, the Chromebook may not start any more. Keyboard, sound or touchpad may not work either.
Take a usual PC or laptop with a 64-bit Intel or AMD processor instead. There you can try Valcon from a USB stick without changing the disk.

## Does Valcon work on a tablet, with touch and a pen?
Keywords: touchscreen, touch screen, stylus, pen, drawing tablet, wacom, surface, 2 in 1, convertible, on-screen keyboard, virtual keyboard, ipad, android tablet, rotate screen
Perhaps, but no real tablet has been tried yet. It needs a 64-bit Intel or AMD processor, so an iPad or an Android tablet can't run it. KDE Plasma knows touch, pens and turning the screen. Try it from a USB stick first, with a keyboard at hand.
In Valcon Settings (Meta+Shift+X), turn on "Advanced settings" at the bottom left. Then look under "More options" of these pages:
- Devices, Keyboard: "On-screen keyboard". Choose Maliit there.
- Devices, Mouse and touchpad: "Drawing tablet", for pens.
- Desktop and screen, Screen: "Touch screen gestures".

## How do I delete a file for good?
Keywords: delete permanently, delete forever, skip trash, erase file, empty trash, recycle bin, get rid of file, remove file, shift delete, delete folder, shred
A file deleted for good doesn't come back, so look at its name twice. In Valcon Files, choose the file and press Shift+Delete. The Delete key alone only moves it to the trash, where you can still get it back.
To empty the trash: Valcon Settings (Meta+Shift+X), Devices, Storage.
Copies can still be in your backups. On a stick or an SSD, special programs may find remains of a deleted file. Against that, only an encrypted disk helps.

## How do I install a program?
Keywords: install app, get an app, new program, add software, download program, app store, setup, where do i get apps, apt install, install something
Open Valcon Store: press Meta and type `store`. Type the program's name, click it and press the button to get it. It then appears in the Start menu.
- A file from a website: double-click it. The store shows what it can do with it, or the closest app for Valcon.
- In a terminal: `sudo apt update && sudo apt install NAME`, for programs from Debian.
Take files only from a maker that you trust.

## How do I back up my files?
Keywords: backup, back up, save my files, make a backup, start backup, copy of my files, safety copy, protect my data, external disk, time machine, home folder, documents
With Valcon Backup and a USB disk. Connect the disk, open Valcon Backup from the Start menu, choose the disk, press "Continue" and set a passphrase. Then press "Start first backup". Leave "Back up by itself every day" on, and it goes on by itself whenever the disk is connected.
- It copies your home folder, encrypted. What is on the disk already stays.
- Write the passphrase down. Nobody can recover it.
- Now and then, restore one file as a test.

## Can I install Valcon without a USB stick?
Keywords: no usb stick, without usb, no pendrive, no flash drive, install from dvd, from windows directly, usb port broken, virtual machine instead, external disk, download and install, iso
On the computer's own disk: not from inside Windows. The computer has to start from the Valcon image, and that is on a stick, on another USB disk, or on a DVD if the image fits on it. Writing the image deletes everything on that stick or disk.
Without any of these, take the ready-made virtual machine for VMware or VirtualBox. It runs in a window of the system that you have now, needs no installer, and changes nothing else on the computer. Have 20 GB free to begin, and 40 GB to use it for longer.

## Do I have to turn off Secure Boot for Valcon?
Keywords: secure boot, secureboot, disable secure boot, bios setting, uefi, install with secure boot on, security violation, does valcon start, turn on secure boot again, firmware
No. Valcon starts and installs with Secure Boot on or off, so leave it on. Two things depend on it:
- NVIDIA's driver: with Secure Boot on, you approve it once, at a blue screen after the restart. The window Graphics shows the steps.
- Hibernate works only with Secure Boot off. Normal sleep doesn't need that.
To see if it is on, open Valcon Settings, Security, Safety check. You change it in the computer's own firmware settings, not in Valcon. If Windows is on the disk with BitLocker, save its recovery key before you change it, because Windows can ask for it.

## I forgot my vault password
Keywords: forgot vault password, recover vault password, reset vault password, lost password of valcon vault, open vault without password, locked out of vault, forgotten
Nobody can recover it, neither Valcon nor CAZO NET. Without the password, what is in that vault stays closed, and an older copy in a backup needs the password that it had then.
Before you give up, try the keyboard language and Caps Lock, and look where you keep other passwords. Your other vaults have passwords of their own and still open. Don't delete the vault while you may still remember it.

## How do I delete a vault?
Keywords: delete vault, remove vault, erase vault, get rid of vault, old vault, destroy vault, delete vault without password, vault folder, empty vault
Deleting a vault destroys all its notes, pictures and files for good, so save copies of what you still need first. - Open Valcon Vault and choose the vault. If it is open, lock it first.
- Where it asks for the password, press "Delete", then "Move to the trash". You don't need the password for this.
- Empty the trash. Until then the vault is still there, locked.
A client's vault from Client mode is in `~/engagements/NAME/vaults`. Older copies can still be in your backups.
To delete a single entry, open the vault and press the button with the tip "Delete this entry".

## How do I remove a VPN?
Keywords: delete vpn, remove vpn client, vpn profile, vpn connection, uninstall vpn, old vpn, wireguard config, openvpn file, ovpn, get rid of vpn, client vpn, vpn list
Click the shield in the bar, turn the VPN off, choose it in the list under "Your VPN", press "Remove" and confirm. This deletes the VPN and its keys from this computer, so keep the original file if you may need it again.
- "Remove" is gray while a VPN is on.
- In a terminal: `valcon-privacy list`, then `valcon-privacy remove NAME`.
If you installed an app of your VPN provider, remove that in Valcon Store, Updates, My apps.

## Can each monitor have its own wallpaper?
Keywords: different wallpaper per monitor, two wallpapers, second screen background, dual monitor background, separate picture for each screen, wallpaper on one screen only, multiple monitors
Yes, in KDE's own page for wallpapers. Open Valcon Customize (Meta+C), More, Wallpaper. With two screens connected, turn off "Set for all screens" if it is on. The page then shows both screens: click one, choose its picture and press "Apply". Then do the same for the other.
The page "Wallpapers" in Valcon Customize always puts one picture on all screens. So a picture that you choose there replaces both, and a change of the theme can do that too.

## Can the theme change by itself between day and night?
Keywords: light theme during the day, dark mode at night, automatic dark mode, auto dark mode, schedule theme, light by day, sunset, sunrise, switch theme on time, day and night, timer
No, Valcon has no setting that changes between light and dark by the clock. By hand it is quick:
- Meta+Shift+C goes to the next theme.
- Valcon Customize (Meta+C), Themes, has "Light" and "Dark" to click.
- In a terminal: `valcon-desktop theme light` or `valcon-desktop theme dark`.
What can run by the clock is the night light, which makes the colors warmer: Valcon Settings, Desktop and screen, Screen, Night light, "At set times" or "Sunset to sunrise".

## How do I delete Windows and keep only Valcon?
Keywords: remove windows, get rid of windows, only valcon, stop dual boot, delete windows partition, erase windows, use whole disk, uninstall windows, free space from windows, single system
This deletes Windows with all its programs and files. The clean way is to install Valcon again on the whole disk, which also deletes your present Valcon. So go in this order:
1. Copy what you need from Windows, then back up your home folder with Valcon Backup to a USB disk. Do a test restore of one file, and know the passphrase.
2. Start Valcon from the stick and install with "Erase disk". Look twice at which disk that is.
3. Open Valcon Backup, choose the USB disk, and restore your home folder. Get your apps from the store again.
Don't just delete partitions: Valcon may need the small one named EFI to start, and it doesn't grow into the free space by itself.

## How do I remove Valcon and go back to Windows?
Keywords: uninstall valcon, delete valcon, get windows back, return to windows, only windows, remove linux, stop dual boot, reinstall windows, dont want valcon, remove from disk
This deletes everything in Valcon. First copy your files to a USB disk that Windows can read, such as exFAT. Windows can't open Valcon's disk or its backups.
If Windows is still there:
1. Make a Windows installation stick, in case Windows needs a repair to start. Save the BitLocker key.
2. In the computer's firmware settings, put Windows first, and check that it starts without Valcon's menu.
3. Only then delete Valcon's partitions in Windows' Disk Management. Never touch the EFI, Windows or recovery ones. If unsure, leave them.
If Valcon replaced Windows, install Windows from Microsoft's stick. That deletes the disk, and Valcon can't bring the old Windows back.

## My backups take too much space. Can I delete old ones?
Keywords: delete old backups, backup disk full, backup too big, clean up backups, free space on backup disk, remove backups, how many backups are kept, not enough space for backup, prune
Yes. In Valcon Backup, press "Restore files", choose a backup in the list "Backups" and press "Delete backup". Files that are only in that backup are gone for good. Valcon also removes old ones by itself. It keeps all of the last 2 days, then one for each of 14 days, 8 weeks and 24 months. Only what changed takes new space.
To need less, press "Leave out a folder", for example for games or videos. The space comes back slowly, as the older backups go.
To start over, delete the folder "Valcon Backup" on the disk. That destroys every backup in it for good, those of other computers too. Then choose "More", "Use another disk or server", pick the disk, and make a new backup at once.

## How do I back up to a USB stick every week?
Keywords: weekly backup, automatic backup, schedule backup, backup every week, back up usb stick, set up backup, start backup, how often, daily backup, backup by itself, pendrive, external disk
Connect the stick and open Valcon Backup. Choose the stick, press "Continue", set a passphrase and leave "Back up by itself every day" on. After "Start first backup", choose "Every week" beside "When".
- What is on the stick stays. It only gets a folder "Valcon Backup".
- If the stick isn't connected when a backup is due, the backup starts when you connect it.
- Nobody can recover a lost passphrase, so write it down.
Sticks wear out, so a USB disk is safer. The stick that Valcon itself runs from can't be used.

## The app I want is not in Valcon Store
Keywords: app missing, cant find app, app not found, not in the store, program not available, install from website, other source, search finds nothing, no results, nothing has this name, snap, aur
Try these, in this order:
- Is the internet on? Without it, most apps don't show up. The first time, the store has to get its list.
- Press "Search every Debian package" under the results. It also finds tools for the terminal.
- Use the program's website in Firefox. Many work there without an app.
- Download it from its maker: an AppImage, a `.deb` for Debian 13, or an `.exe` for Windows. Double-click the file, and the store shows what it can do with it. Take only files from a maker that you trust.
Files that end in `.rpm`, snaps, and apps for Android or a Mac don't run here. The store then looks for a similar app.

## How do I update all my apps at once?
Keywords: update all apps, upgrade programs, update everything, app updates, new version, update button, flatpak update, update firefox, apps out of date, check for updates, upgrade all
There are two places, because apps come from two sources:
- Valcon Store, Updates, "Update all": your apps from Flathub. The button shows only when there is something new.
- Valcon Settings, Security, Updates, "Check now", then "Install all": the system, Firefox and all apps from Debian.
In a terminal: `flatpak update` for the first, `sudo apt update && sudo apt upgrade` for the second.
Neither updates programs for Windows or AppImages that you got from a website. For those, look at the maker's page.

## Can I use my Valcon stick on another computer?
Keywords: use stick on another pc, valcon storage other computer, take valcon with me, portable, same stick two computers, different laptop, boot stick elsewhere, carry my files, move stick
Yes. The files, settings and networks in Valcon Storage are on the stick, not on the computer. Shut Valcon down before you pull the stick out. Plug it into the other PC, open that PC's start menu (often F12, F9, F8 or Esc), choose the stick and type your passphrase. If you press Enter without it, Valcon starts without your files. They are still there.
The PC needs a 64-bit Intel or AMD processor, so no Mac with an Apple chip. Its own disk isn't changed unless you install Valcon. Don't format the stick if Windows offers it: that can destroy your files.

## Can I sync my settings between two computers?
Keywords: sync settings, synchronize, two computers, same settings on both, copy settings, transfer settings, valcon account, cloud sync, second pc, laptop and desktop, move configuration
No, Valcon has no account and no sync. You can copy them once, best to a Valcon that you have just installed:
- On the first computer, make a backup with Valcon Backup on a USB disk. It holds your home folder, with the look and the settings of your apps.
- On the second, open Valcon Backup, choose that disk, enter its passphrase, press "Restore files" and choose the home folder. Then log out and in. Apps and settings for the whole computer don't come along.
Later changes stay on the computer where you make them. For bookmarks and passwords, Firefox has its own sync.

## Can I run an .exe file from Windows?
Keywords: exe, .exe, msi, install exe, open exe, run exe, windows program, windows app, setup.exe, start exe file, wine, double click exe
Many run. Double-click the file, and Valcon Store shows the same app for Valcon first, if there is one. If you want the Windows version, press "Run it". The first time, that also gets Windows support, 113 MB.
The program runs apart from your files: it sees only the folder `Windows` in your home folder. Drivers, the newest Microsoft Office and Adobe's programs don't work. Games are better started through Steam. Open only files from a maker that you trust.

## How do I hide the bar automatically?
Keywords: autohide, auto hide bar, hide dock, hide taskbar, bar only when i need it, more room, bar hides itself, show bar on hover, make bar disappear
Open Valcon Customize (Meta+C), Bar, and choose "Only at the edge" under "When it shows". Move the pointer to that edge of the screen, and the bar comes back.

## Where does a Windows program save my files?
Keywords: windows program saved my work, cant find the file, my documents of a windows program, open file shows nothing, program doesnt see my documents, exe files location
In the folder `Windows` in your home folder. That is the program's Documents, Downloads and Pictures, and the only folder of yours that it sees. So copy a file there before you want to open it in the program, and look there for what it saved.

## Is my backup passphrase stored on this computer?
Keywords: backup passphrase saved, stolen laptop, thief, where is the passphrase kept, disk not encrypted, daily backup password, read my passphrase
Yes, if the backups start by themselves: it lies readable in `~/.config/valcon-backup/passphrase`. Whoever takes a disk that isn't encrypted can read it, and your files on that disk too. If you choose "Only when I start it" beside "When", it isn't kept.
An encrypted disk protects both when the laptop is stolen.

## How do I get an older version of a file from the backup?
Keywords: overwritten file, previous version, file from weeks ago, last month, old version of a document, saved over, history, valcon backup, go back in time
Open Valcon Backup, press "Restore files", choose a backup from before the change, search for the file and restore it to a new folder. So the present one stays.
Valcon Backup keeps everything of the last 2 days, then one backup for each of 14 days, 8 weeks and 24 months. A version that existed only between two of those is gone.

## How do I make a scanned page searchable?
Keywords: ocr, recognize text in scans, scan to text, scanned letter, searchable pdf, german scan, garbage text, tesseract, copy text from scan
Choose the language of the page. Open Valcon Settings (Meta+Shift+X), Devices, Printers and scanners, and add it beside "Recognize text in scans". That needs the internet, and only English is there at first. Then choose that language in the scanner program when you save the scan as a PDF.

## The screen flickers or freezes when I don't touch anything
Keywords: laptop screen flickers, freezes for a second, fine when i move the mouse, panel self refresh, flicker when idle, screen stutters, flashing
Open Valcon Settings (Meta+Shift+X), Desktop and screen, Screen, and turn off "Let the screen rest while nothing moves". It works after a restart, and the battery lasts a little shorter.
