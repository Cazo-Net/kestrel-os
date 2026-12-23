# Backup, privacy and security
Keywords: backup back copies restore lost recover undo update broke broken rollback usb stick vpn privacy private tor anonymous hide browser shield security harden protect firewall suspicious malware virus inspect freeze frozen crash hang fingerprint finger
- To open an app below, press the Meta key and type its name.
- Valcon Backup: encrypted backups of your files to a USB disk or your own server. Choose the disk and a passphrase, then it backs up every day. Restore files there too. Without the passphrase a backup cannot be opened.
- Valcon Storage: on the live USB stick, keeps files and settings, encrypted. Set it up once from the launcher.
- VPN: click the shield icon in the bar. It turns your own WireGuard or OpenVPN connection on and off, and can block everything outside it. Your own address in the VPN stands beside it; click to copy, or run `valcon-privacy address`. Without one, open Valcon Privacy and choose Get a free VPN, or add a file with `valcon-privacy import FILE`. Private Browser uses Tor. Neither makes you anonymous.
- Valcon Security: security mode, one switch for a stricter firewall, new USB devices blocked and a quicker screen lock.
- Unlock with a finger: Valcon Settings, Security, Users, Fingerprint. It shows only if the computer has a reader that Linux knows. Logging in and `sudo` still need the password.
- Valcon Inspector: right-click a suspicious file, then Inspect with Valcon. It cannot prove that a file is safe.
- A frozen app: Meta+Shift+Q closes it.
- An update broke something (installed Valcon): Valcon Settings, Security, Updates, then Go back, or `sudo valcon-undo back` and restart. If Valcon no longer starts, the boot menu offers "Valcon did not start? Undo an update".
