## Can a game or Steam read my private files?
Keywords: is it safe, steam safe, spy, games see my files, access documents, photos, privacy, malware in a game, virus, sandbox, hacked, client files, webcam, microphone
In the normal Steam on your desktop: no. Steam and its games run in a sandbox and can't open your files or the drives that you plug in. They can still use the network, the microphone and the camera, and they can watch the keys and windows of other programs that use X11.
A game that you add yourself as a file, under **Games** in Valcon Settings, is not in that sandbox. It can open your files like any program that you start. Add only files that you trust.

## Steam doesn't start since I allowed my home folder
Keywords: steam won't open, steam not starting, steam stopped right after it started, steam broken, permission, app permissions, home folder, all my files, launch problem, steam wont launch, fix steam
Take that permission back. Steam refuses to start while it may open your whole home folder.
- Open Valcon Settings, **Security**, **App permissions**.
- Press **Change** beside Steam, then **Remove** beside the home folder. **Reset** is not the same: it gives Steam what its maker asked for, also other drives.
- Open Steam again.
For games on another drive, use **Another folder** and choose only the folder of the games.

## How do I uninstall Steam, and are my saves lost?
Keywords: remove steam, delete steam, get rid of steam, uninstall, saves, savegames, save files, progress lost, cloud saves, steam cloud, delete all games, free space, clean up
**Saves that are not in Steam's cloud are lost**, and the games are deleted too. What you bought stays in your Steam account. Check the cloud first.
- Open Valcon Gaming, scroll to **Remove Steam** and press **Remove**.
- Games in Steam folders on other drives stay. The question names those folders, and you can delete them yourself.
To remove only one game, do it in Steam.
In a terminal, `valcon-gaming steam --remove` removes Steam at once, without a question.

## Remove the separate account for games
Keywords: delete gaming account, uninstall gaming mode, get rid of gaming user, remove gaming, heroic uninstall, delete games, keep games, saves, undo add gaming, remove epic, second user
You choose if the games stay. In your own account, open Valcon Gaming, press **Open** beside **A separate account for games**, then **Remove gaming**.
- With **Delete the games and saves too** off, they stay on the disk and come back when you add gaming again.
- With it on, everything in that account is deleted for good.
In a terminal: `sudo valcon-gaming remove` keeps the games, `sudo valcon-gaming remove --delete-games` deletes them. The Steam on your own desktop is a different one and stays.

## Do I need the separate account for games?
Keywords: gaming account, gaming mode, second user, why another account, separate login, what is gaming, epic, gog, heroic, battlenet, difference, steam twice, download games again
Not for Steam: that runs on your own desktop. You need the account for Epic, GOG and Amazon games, Battle.net, GeForce NOW and Fortnite's Linux beta, or to keep games further away from your work.
- To add it, open Valcon Gaming, press **Open** beside **A separate account for games**, then **Add gaming**, and choose a password of its own.
- Its Steam is separate from the one on your desktop, so games there are downloaded again.

## How do I get into the gaming account and back?
Keywords: switch user, change account, log in as gaming, gaming login, go back to my desktop, leave gaming mode, log out, exit, return to work, stuck in gaming, where is my desktop
Open **Gaming mode** in the applications menu. Your screen locks and the login screen opens. Log in there as `gaming`, with the password that you chose for it. Valcon Gaming then opens over the whole screen.
To go back, press **Log out** at the top of that window, and unlock your own desktop. Don't just switch away: until you log out, Steam keeps running, and games there can use the microphone and the camera.
Never type your work password in the gaming account. Valcon doesn't ask for it there.

## Where is the Epic Games launcher?
Keywords: epic games, epic launcher, epic store, install epic, gog galaxy, gog, amazon games, prime gaming, heroic, free games, my epic library, egs
Epic's own launcher isn't used on Valcon. Heroic opens your games from Epic, GOG and Amazon, and it runs in the separate account for games.
- Open Valcon Gaming, press **Open** beside **A separate account for games**, and **Add gaming**.
- Log in as `gaming`, choose **Epic, GOG and Amazon games**, then **Get Heroic**. It is a 1.6 GB download.
- Sign in to your store in Heroic.
Heroic only sees its own folder `~/Games/Heroic` and other drives, not `Downloads`. No game from these stores has been played on Valcon yet.

## How do I install Battle.net, World of Warcraft or Diablo?
Keywords: battle.net, battlenet, blizzard, wow, world of warcraft, diablo, overwatch, ea app, origin, ubisoft connect, uplay, launcher, install launcher, windows launcher
In the separate account for games: open Valcon Gaming, press **Open** beside **A separate account for games**, and **Add gaming**. Log in as `gaming`, then:
- Choose **Windows games from files, and Battle.net**, and press **Get it** (0.8 GB).
- Choose **Add a game**, then **Get Battle.net, for World of Warcraft and Diablo**.
- For the EA app or Ubisoft Connect, download the installer from its maker and choose it under **Add a game**.
The installers were tried. Signing in and playing were not.

## Can I play Valorant, League of Legends, GTA Online or FC?
Keywords: valorant, league of legends, lol, riot, vanguard, gta, gta v, gta 6, gta online, fifa, ea fc, roblox, does it work, fix, linux not supported, kernel anti-cheat, faceit
No. On Valcon's list, their makers refuse Linux online: Valorant, League of Legends, Grand Theft Auto V, EA SPORTS FC and Roblox. FACEIT's own program is for Windows only. No setting changes that, and tricks get accounts banned. What you play alone in such a game may still work.
What you can do: play it in Windows if this computer has one, or see if GeForce NOW has the game. For any other game, press **Look up** beside **Does my game run?** in Valcon Gaming. This can change with every update of a game.

## Can I get banned for playing on Linux?
Keywords: ban, banned, account banned, vac ban, anticheat ban, is it allowed, risk, cheat, lose my account, proton ban, safe to play online, kicked, easy anti-cheat, battleye
Valcon can't promise anything about bans, because each game's maker decides. It never hides from an anti-cheat and changes nothing in a game. Tricks that pretend to be Windows can cost you the account, so leave them.
Before you play online, press **Look up** beside **Does my game run?** in Valcon Gaming, and type the game's name. It shows if the game runs, which anti-cheat it has, and what players say about it. The list comes from players and can be late.

## What does my computer need for Fortnite on Linux?
Keywords: fortnite, fortnite linux, fortnite beta, epic anticheat, secure boot, tpm, iommu, vt-d, fortnite nvidia, doesn't qualify, strict anti-cheat, requirements, bios
Secure Boot, TPM 2.0 and IOMMU (VT-d or AMD-Vi) must be on in the BIOS, and NVIDIA's driver must not be installed: Epic refuses it, and no setting changes that. Players report that the processor needs AVX-512, too.
To check, add the separate account for games first. Then, in your own account, open Valcon Gaming, press **Open** beside that account, then **Fortnite and Call of Duty**, **Fortnite's beta for Linux**. If all is met, **Restart for them** prepares the next start. Fortnite itself was never started on Valcon. With an NVIDIA card, use GeForce NOW.

## Restart into Windows for one game
Keywords: dual boot, boot windows, switch to windows, start windows, reboot to windows, next start, call of duty, warzone, battlefield, play in windows, go back to valcon, bootnext
Save your work first, because the computer restarts. This needs Windows beside Valcon on the same computer, and UEFI.
- Open Valcon Gaming in your own account, and press **Open** beside **A separate account for games**.
- Choose **Fortnite and Call of Duty**, then **Restart into Windows**.
Or type `sudo valcon-gaming windows` and restart. Only the next start is Windows. After that, the computer starts as usual. If the button isn't there, Valcon found no Windows that this computer can start.

## What do I need for GeForce NOW?
Keywords: geforce now, gfn, cloud gaming, stream games, play without graphics card, nvidia cloud, internet speed, free plan, weak pc, old laptop, game streaming, subscription
A real graphics card that decodes video with Vulkan, such as a GeForce 10 or newer, and 25 Mbit/s for 1080p at 60 frames a second. It doesn't open in a virtual machine. Games that cost money you buy as usual, and not every country has a free plan.
It is in the separate account for games: log in as `gaming`, choose **Fortnite and Call of Duty**, then **Get GeForce NOW** (1.1 GB). It wasn't tested with a real card or an account yet. NVIDIA itself supports the app on Ubuntu.

## Do I have to turn off Secure Boot for NVIDIA's driver?
Keywords: secure boot, disable secure boot, bios, uefi, nvidia, mok, blue screen, enroll mok, perform mok management, code, password asked at boot, driver not loading, signed driver
No, leave it on. You approve the driver once, with a code of 8 digits.
- **Graphics** shows the code after it installed the driver. Take a photo: the next screens don't show it.
- Restart. At the blue screen, press any key.
- Choose **Enroll MOK**, **Continue**, **Yes**, and type the code. Then choose **Reboot**.
Missed it or lost the code? `sudo valcon-graphics approve` makes a new one, then restart. That blue screen is normal, not a crash.

## Should I download the driver from nvidia.com or AMD?
Keywords: nvidia website, driver download, geforce experience, nvidia app, run file, exe driver, amd adrenalin, radeon software, install driver, driver booster, directx, game ready driver, device manager
No. Drivers for Windows don't work here. Open **Graphics** from the applications menu instead. It names your card and offers **Get NVIDIA's driver** if your card needs it.
- NVIDIA GTX 750 and newer: get the driver there. It needs 4 GB of free space, and a restart.
- AMD and Intel: nothing to install, the driver is part of Valcon.
- Older NVIDIA cards: only the free driver, which is slow in games.
You don't need GeForce Experience, AMD Adrenalin, DirectX or a driver finder.

## How do I update my graphics driver?
Keywords: update driver, new nvidia driver, latest driver, driver version, mesa update, driver out of date, game needs newer driver, upgrade gpu driver, 580, amd driver update
It is updated together with your other updates: Valcon Settings, **Security**, **Updates**. There is no separate updater.
- NVIDIA GTX 16, RTX 20 and newer: updates come from NVIDIA with the others.
- NVIDIA GTX 750 to GTX 1080: this driver has no updates of its own. A newer one comes only with an update of Valcon.
- AMD and Intel: the newest free drivers arrive with the automatic updates.
**Graphics** and `valcon-graphics status` show what your card uses now. Restart after a new driver.

## How do I remove NVIDIA's driver?
Keywords: uninstall nvidia driver, get rid of nvidia, black screen after driver, ddu, go back to nouveau, free driver, broken driver, driver crash, sold my card, change to amd
Open **Graphics**, press **Remove** under NVIDIA's driver, then **Remove** again, and restart. In a terminal: `sudo valcon-graphics remove nvidia`, or `nvidia-580` for a GTX 750 to GTX 1080. Valcon goes back to the free driver, and games get slower. Your files and games stay.
If the screen is black: restart, tap F4 until the start menu shows, choose **Valcon OS (if the screen stays black)**, and remove the driver from there.

## My graphics card is loud or hot: limit its power
Keywords: gpu hot, fan noise, loud fans, quiet, cooler, power limit, watt, tdp, undervolt, temperature, overheating, card noise, msi afterburner, fan curve, overclock, coil whine
Open Valcon Settings, **Power**, **Power and battery**, and choose a lower value at **Graphics card power**, such as one that begins with **Cooler**. The card gets cooler and quieter, and games a little slower. **Standard** is the maker's own value. Valcon sets your choice again after each restart.
If the row is missing, your card doesn't allow it. That is so for Intel's cards, many laptops, and NVIDIA cards without NVIDIA's own driver. It was only tried with pretended cards.
For fan curves there is LACT in Valcon Store, but a wrong curve can overheat a card. MSI Afterburner is for Windows.

## The frame counter doesn't show in my game
Keywords: show fps, fps counter, frame counter missing, right shift f12, mangohud not working, overlay, frames per second, fps display, limit doesn't work, hide fps
It works only in games that run in Steam or in the gaming account, and only if they draw with Vulkan. Windows games through Proton with Direct3D 8 to 12 do. In GeForce NOW and in games that you added as a file, there is none.
- Press `Right Shift` + `F12` in the game. The left Shift key does nothing.
- Or turn on **Frame counter** in Valcon Settings, **System**, **Games**.
- To leave it out of one game, set the launch option `MANGOHUD=0 %command%` in Steam.

## Why is the frame limit 141 and not 144?
Keywords: fps cap, capped fps, 141 fps, 144hz, 165hz, 237, gsync, freesync, vrr, three frames less, input lag, unlock fps, remove fps limit, vsync, best fps limit
That is on purpose. If your monitor has variable refresh (FreeSync, G-Sync Compatible), it can wait for each frame only below its top speed. A game that reaches it answers later. So the highest limit offered is three frames less: 141 for 144 Hz, 162 for 165 Hz.
No limit is set until you choose one. To remove it, choose **None** at **Frame limit** in Valcon Gaming, or in Valcon Settings, **System**, **Games**. It works at once, also in a running Steam game.

## My monitor flickers in games
Keywords: screen flicker, flickering, brightness flicker, blinking, freesync, gsync, vrr, adaptive sync, variable refresh rate off, black flashes, since i started a game, tearing
Turn off variable refresh. Valcon switches it on with the first game for monitors that can do it, and some flicker with it.
- Open Valcon Settings, **Desktop and screen**, **Screen**, and turn on **Show advanced settings**.
- Set **Variable refresh rate** to **Off**, and press **Keep** within 15 seconds.
It stays off, also with the next game. If a laptop's own screen flickers outside of games, turn off **Let the screen rest while nothing moves** on the same page, if it is there, and restart.

## Game mode doesn't start, or starts with the wrong program
Keywords: game mode, gamemode, game not detected, add a game, not a game, wrong app detected, video player, turn off game mode message, popup, performance mode, full power, battery, my game is missing
You can correct both in Valcon Settings, **System**, **Games**.
- Not noticed: choose it at **An app that you have**, or add the file that starts it at **A file**. A game that is in no menu and stays in a small window isn't noticed by itself.
- Wrong program: press **Not a game** beside it.
- Only the message bothers you: turn off **Say when it starts**.
Steam games are found by themselves. On battery, game mode doesn't switch to full power, so plug the laptop in.

## Connect an Xbox, PlayStation or Switch controller
Keywords: xbox controller, ps5, ps4, dualsense, dualshock, switch pro, joycon, gamepad, bluetooth controller, pair, pairing, wireless, connect controller, xbox adapter, dongle, switch 2
With a cable, plug it in: most work at once. Over Bluetooth, open Valcon Settings, **Network**, **Bluetooth**, and put it in pairing mode:
- Xbox: hold the small button at the top until the light blinks fast.
- PlayStation: hold Create or Share, and the PS button.
- Nintendo Switch: hold the small button at the top or between the rails.
The Xbox wireless adapter has no driver here. Switch 2 controllers don't work in most games. Turn off security mode first. No real controller was tried yet.

## Is my controller broken? Test buttons and stick drift
Keywords: test controller, stick drift, drift, joystick test, gamepad tester, joy.cpl, button not working, vibration, rumble, calibrate, controller battery, dead zone, wheel, flight stick
Open Valcon Settings, **Devices**, **Controllers**, and press its buttons. The drawing lights up what you press and moves with the sticks. If a stick moves there without your hand on it, it drifts. **Vibrate** tests the motors, and the battery stands beside the name.
If a Bluetooth controller is connected but sends nothing, remove it from Bluetooth and add it again. An Xbox controller may need newer software first: update it on an Xbox, or on Windows with the Xbox Accessories app. A cable works meanwhile.

## The controller works in the desktop but not in a Steam game
Keywords: steam input, controller not detected in game, remap buttons, gyro, touchpad, back buttons, controller layout, controller settings, wrong buttons, steam controller, motion
Turn off Steam Input for that game: in Steam, right-click the game, **Properties**, **Controller**.
If you want to change buttons in Steam, or use motion and touchpads, turn on **Steam's own controller settings** in Valcon Settings, **Devices**, **Controllers**, and start Steam again. Know the price: while it is on, every program that you run, also a game, can type and click in your other windows. That is why it is off at first. Most games don't need it.

## Change DPI or turn off mouse acceleration
Keywords: dpi, mouse sensitivity, polling rate, 1000hz, hz, mouse acceleration, enhance pointer precision, raw input, aim, gaming mouse, logitech, razer, g hub, synapse, mouse too fast
Open Valcon Settings, **Devices**, **Mouse and touchpad**.
- Acceleration off: turn on **Show advanced settings**, then **Same speed however fast you move**.
- **Sensitivity** (DPI) and **Reports per second** appear under **Kept in the mouse**, if Valcon knows your mouse. The mouse remembers them. More reports use more battery.
You don't need G HUB or Synapse for that. If the rows are missing, move the mouse to wake it, or it isn't supported. No real gaming mouse was tried yet.

## Record a game, stream it, or save clips
Keywords: record gameplay, screen recording, obs, twitch, youtube, stream, clip, shadowplay, game bar, medal, nvidia highlights, capture, video of game, instant replay, last 30 seconds
For a quick video, press `Meta+Shift+R` and draw around the area. The screenshot tool Spectacle also records a window or the whole screen. Videos go to the folder `Screencasts` in your videos.
For streaming, scenes and your own voice, get OBS Studio from Valcon Store. ShadowPlay and the Xbox Game Bar don't exist here. Searching the store for "shadowplay" shows GPU Screen Recorder and OBS Studio.
Before you share or stream a whole screen, close client work.

## Friends hear my keyboard or an echo in voice chat
Keywords: discord, voice chat, background noise, echo, noise suppression, krisp, rtx voice, nvidia broadcast, mic, microphone quality, teamspeak, party chat, fan noise, headset, typing sounds
Open Valcon Settings, **Sound**, and turn on **Clear voice** under **Input**. It takes noise and echo out of the microphone, for every call, game and recording. Nothing is installed, and your voice doesn't leave the computer for it. It replaces RTX Voice or Krisp, but was never tried with a real voice.
On the same page, look that the right **Microphone** is chosen. An echo mostly comes from speakers, so a headset helps too. Discord is in Valcon Store.

## A game is frozen and I can't get out
Keywords: game froze, frozen, stuck, hang, crash, not responding, black screen in game, close game, kill game, alt f4, task manager, ctrl alt del, full screen, exit game
Press `Meta+Shift+Q` (the Windows key, Shift and Q) and confirm. It ends the game and leaves Steam open. What you didn't save in the game is lost.
- If the mouse pointer still doesn't move after a minute, the graphics driver hangs. Hold the power button. That is the last way, because unsaved work in all programs is lost.
- If a message says that memory ran out, close other programs before you play again.
There is no Ctrl+Alt+Del window as in Windows. `Meta+Esc` opens Valcon Monitor, which shows and ends programs.

## My backup is huge because of games
Keywords: backup too big, backup full, backup slow, exclude games, steam in backup, save games backup, backup saves, leave out folder, external disk full, game saves, backup gaming account
Valcon Backup copies your home folder, and Steam's games lie in it. Leave them out: open Valcon Backup, press **Leave out a folder**, and choose this one. Its name begins with a dot, so it may be hidden: type the path.
`~/.var/app/com.valvesoftware.Steam/.local/share/Steam/steamapps/common`
Don't leave out all of Steam: the saves of many Windows games lie beside it, in `compatdata`. Steam can download the games again.
The separate gaming account is **not** in your backup, with its saves. For these, look if the game saves in its store's cloud.

## I have a game as an .exe file. How do I play it?
Keywords: exe game, setup.exe, install windows game, non-steam game, game from disc, gog installer, downloaded game, play exe, wine, proton, controller not working in exe, msi, itch
Best through Steam: in Steam, choose **Games**, then **Add a Non-Steam Game**. The file must lie where Steam may look, because Steam can't see your files.
Or use the separate account for games: **Windows games from files, and Battle.net**, **Add a game**, **Choose a file**. Each game gets a small Windows of its own in `~/Games`. **Remove it** deletes that, with the saves.
A double click with **Run it** in Valcon Store is meant for programs, not games: controllers don't work there. Open only games from a source that you trust.

## Blender renders on the processor and is slow
Keywords: blender, blender gpu, cycles, render slow, cuda, optix, hip, rocm, gpu not detected in blender, 3d, install blender, rendering, graphics card blender
Blender needs the right part for your card. Open **Graphics** from the applications menu and look at the facts at the bottom.
- NVIDIA GTX 750 and newer: get NVIDIA's driver there, and restart.
- AMD RX 5000 and newer: get **AMD's runtime** there (230 MB), and restart.
- Intel, and older AMD or NVIDIA cards: final renders use the processor. Valcon has no part that changes it.
Get Blender in **Graphics** too. Debian's own version can't render on the card. Valcon's chooses the card at its first start. Not tried with a real card yet.
