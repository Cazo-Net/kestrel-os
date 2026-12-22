# About Valcon OS
Keywords: install installer windows disk live restart shutdown reboot encrypt software package program app update upgrade apt valcon version system kernel debian about cazo company what who made os-release info
Valcon OS is a desktop system by CAZO NET for penetration testing and bug bounty work with permission (map a company's attack surface, check it for weaknesses, confirm them and report), and for gaming. It is built on Debian 13 with the KDE Plasma desktop. Valcon was called Kestrel OS before.
- valcon-info shows the version, kernel and memory.
- It is an alpha preview, tested in virtual machines.
- A live system (from a USB stick or DVD) is not installed yet. To install Valcon on the disk, start "Install Valcon OS" in the dock or the boot menu. It takes the whole disk or, if you choose, a place beside Windows, and encrypts by default. Back up first.
- Started from a USB stick or DVD without installing, files are lost at shutdown or restart, unless you set up Valcon Storage on the stick.
- An installed Valcon gets security updates every day by itself. For the other updates: sudo apt update && sudo apt upgrade.
- To install software, the easy way is Valcon Store (press Meta, type Store). In a terminal (Meta+Return): sudo apt update && sudo apt install NAME. The assistant cannot install it.
