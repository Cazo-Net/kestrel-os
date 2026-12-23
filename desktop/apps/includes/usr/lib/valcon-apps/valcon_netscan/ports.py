"""Which ports to try, and what is worth knowing about them."""

# Name, and a note where a service on a local network deserves a look. The notes say what the
# service does, not that anything is wrong: the scanner does not test for weaknesses.
KNOWN = {
    21: ("FTP", "FTP sends passwords and files without encryption."),
    22: ("SSH", ""),
    23: ("Telnet", "Telnet sends passwords without encryption. SSH replaces it."),
    25: ("Mail (SMTP)", ""),
    53: ("DNS", ""),
    80: ("Web", ""),
    88: ("Kerberos", ""),
    110: ("Mail (POP3)", "Mail passwords may travel without encryption."),
    111: ("RPC", ""),
    135: ("Windows RPC", ""),
    139: ("File sharing (NetBIOS)", ""),
    143: ("Mail (IMAP)", "Mail passwords may travel without encryption."),
    389: ("LDAP", ""),
    443: ("Web (HTTPS)", ""),
    445: ("File sharing (SMB)", "Shared folders. Check who can open them."),
    465: ("Mail (SMTPS)", ""),
    512: ("rexec", "An old remote command service without encryption."),
    513: ("rlogin", "An old remote login without encryption."),
    514: ("rsh", "An old remote command service without encryption."),
    515: ("Printing (LPD)", ""),
    548: ("File sharing (AFP)", ""),
    554: ("Video stream (RTSP)", "Often a camera. Check that it asks for a password."),
    587: ("Mail (submission)", ""),
    631: ("Printing (IPP)", ""),
    636: ("LDAPS", ""),
    873: ("rsync", "Files can be offered without a password."),
    993: ("Mail (IMAPS)", ""),
    995: ("Mail (POP3S)", ""),
    1080: ("SOCKS proxy", ""),
    1433: ("SQL Server", "A database that other devices can reach."),
    1521: ("Oracle database", "A database that other devices can reach."),
    1723: ("PPTP VPN", "PPTP's encryption is broken. Use another VPN."),
    1883: ("MQTT", "Smart home messages without encryption. Check that it asks for a password."),
    1900: ("UPnP", ""),
    2049: ("File sharing (NFS)", "Shared folders. Check who can open them."),
    2375: ("Docker", "Whoever reaches this port controls the computer."),
    2376: ("Docker (TLS)", ""),
    3000: ("Web", ""),
    3128: ("Web proxy", ""),
    3306: ("MySQL", "A database that other devices can reach."),
    3389: ("Remote Desktop", "Remote control of the screen."),
    5000: ("Web", ""),
    5060: ("SIP phone", ""),
    5353: ("mDNS", ""),
    5357: ("Windows device discovery", ""),
    5432: ("PostgreSQL", "A database that other devices can reach."),
    5555: ("Android debugging", "Whoever reaches this port can control the device."),
    5672: ("AMQP", ""),
    5900: ("VNC", "Remote control of the screen, often without encryption."),
    5985: ("Windows remote management", ""),
    6379: ("Redis", "A database that often has no password."),
    6443: ("Kubernetes", ""),
    7000: ("AirPlay", ""),
    8000: ("Web", ""),
    8008: ("Web (Chromecast)", ""),
    8009: ("Chromecast", ""),
    8080: ("Web", ""),
    8081: ("Web", ""),
    8086: ("InfluxDB", ""),
    8123: ("Home Assistant", ""),
    8443: ("Web (HTTPS)", ""),
    8883: ("MQTT (TLS)", ""),
    8888: ("Web", ""),
    9000: ("Web", ""),
    9090: ("Web", ""),
    9100: ("Printing (raw)", ""),
    9200: ("Elasticsearch", "A database that often has no password."),
    10000: ("Web (Webmin)", ""),
    11211: ("Memcached", "A cache that has no password."),
    27017: ("MongoDB", "A database that other devices can reach."),
    32400: ("Plex", ""),
    49152: ("UPnP", ""),
    62078: ("iPhone or iPad", ""),
}
FIND = (80, 443, 22, 445, 62078)   # enough to make a device answer or refuse
WEB = {80, 631, 3000, 5000, 5357, 5985, 8000, 8008, 8080, 8081, 8086, 8123, 8888, 9000, 9090, 9200, 10000, 32400, 49152}
TLS = {443, 465, 636, 993, 995, 2376, 6443, 8443, 8883}

DEPTHS = {
    "Quick": ("The ports that devices use most", tuple(KNOWN)),
    "Thorough": ("Ports 1 to 10000 and the usual high ones", tuple(sorted({*range(1, 10001), *KNOWN}))),
    "All ports": ("All 65535 ports, which can take an hour", tuple(range(1, 65536))),
}


def looks_like(ports, gateway=False):
    """A guess from the open ports, as words and the name of one of Valcon's line drawings."""
    p = set(ports)
    if gateway:
        return "Router", "access-point"
    if p & {515, 631, 9100}:
        return "Looks like a printer", "printer"
    if p & {554}:
        return "Looks like a camera", "video"
    if p & {62078, 5555}:
        return "Looks like a phone or tablet", "device-mobile"
    if p & {8008, 8009, 7000}:
        return "Looks like a TV or speaker", "device-desktop"
    if p & {135, 3389, 5357, 5985}:
        return "Looks like a Windows computer", "device-laptop"
    if p & {22, 2049, 3306, 5432, 6443}:
        return "Looks like a server or Linux computer", "server-2"
    return "", "device-desktop"
