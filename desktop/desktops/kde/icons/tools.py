"""The icons of the security tools: what each tool does, in the style of apps.py.

Its name is that of the tool in desktop/tools/tools.list, behind "valcon-tool-".
"""
from apps import AMBER, WHITE, bar, dot, line, tile

GREY, DARK = "#8A93A2", "#5A6474"


def ring(x, y, r, color=WHITE, width=3):
    return f'<circle cx="{x}" cy="{y}" r="{r}" fill="none" stroke="{color}" stroke-width="{width}"/>'


def shape(d, color=WHITE):
    return f'<path d="{d}" fill="{color}"/>'


GLOBE = ring(32, 32, 16, width=2.5) + line("M16 32 H48 M32 16 C23 24 23 40 32 48 C41 40 41 24 32 16", WHITE, 2)
WINDOW = '<rect x="14" y="17" width="36" height="30" rx="4" fill="none" stroke="#F2F4F7" stroke-width="3"/>' + line("M14 25.5 H50", WHITE, 2.5)
SHIELD = "M32 14 L47 19 V31 C47 40 41 46.5 32 50 C23 46.5 17 40 17 31 V19 Z"
FOLDER = "M14 21 a3 3 0 0 1 3 -3 H26 L30 22 H47 a3 3 0 0 1 3 3 V43 a3 3 0 0 1 -3 3 H17 a3 3 0 0 1 -3 -3 Z"
ARROW = line("M32 17 V37 M23.5 29 L32 37.5 L40.5 29", AMBER) + line("M18 41 V46 H46 V41")

TOOLS = {
    "get": ARROW,   # downloads a tool that Valcon may not hand on
    # Discover
    "amass": GLOBE + dot(32, 16, 4, AMBER) + dot(17.5, 39, 4, AMBER) + dot(46.5, 39, 4, AMBER),
    "subfinder": line("M32 24 V32 M18 41 V32 H46 V41 M32 32 V41", WHITE, 2.5) + bar(25, 15, 14, 10, AMBER, 3)
                 + bar(13, 39, 10, 9, WHITE, 2.5) + bar(27, 39, 10, 9, WHITE, 2.5) + bar(41, 39, 10, 9, WHITE, 2.5),
    "dnsx": bar(14, 18, 16, 8, WHITE, 3) + bar(14, 30, 16, 8, GREY, 3) + bar(14, 42, 10, 5, GREY, 2.5) + line("M34 33 L40 39 L50 25", AMBER, 3.5),
    "gau": ring(32, 32, 16, width=3) + line("M32 22 V32 L39 36", AMBER, 3.5) + line("M12.5 27 L16 33 L21.5 28", WHITE),
    "gitleaks": line("M23 21 V43 M23 34 C23 28 41 32 41 25", WHITE) + dot(23, 19, 4) + dot(23, 45, 4) + dot(41, 21, 4)
                + shape("M42 33 C45.5 38 47 40 47 42.5 a5 5 0 0 1 -10 0 C37 40 38.5 38 42 33 Z", AMBER),
    "bloodhound": line("M19 43 L25 25 L41 22 L46 40 Z M25 25 L46 40", WHITE, 2.5) + dot(19, 43, 4.5) + dot(25, 25, 4.5) + dot(41, 22, 4.5) + dot(46, 40, 6, AMBER),
    # Scan
    "nmap": shape("M12 32 C18 22 25 18.5 32 18.5 C39 18.5 46 22 52 32 C46 42 39 45.5 32 45.5 C25 45.5 18 42 12 32 Z") + dot(32, 32, 9, "#262B34") + dot(32, 32, 5, AMBER),
    "naabu": "".join(bar(15 + 12.5 * (i % 3), 15 + 12.5 * (i // 3), 9, 9, AMBER if i in (2, 4, 6) else DARK, 2) for i in range(9)),
    "fingerprintx": line("M20 41 C22 36 21 33 21.5 30 A10.5 10.5 0 0 1 42.5 30 C42.5 35 42.5 39 40.5 45", WHITE) + line("M17 33 C17 20 24 15 32 15 C38 15 43 18 45.5 23", WHITE)
                    + line("M27 45 C29.5 39 28 34 28.5 30 A3.5 3.5 0 0 1 35.5 30 C35.5 37 35 42 33 48", AMBER),
    "httpx": bar(15, 16, 34, 13, WHITE, 3) + bar(15, 34, 34, 13, WHITE, 3) + dot(22, 22.5, 2.6, "#C96F08") + dot(22, 40.5, 2.6, "#C96F08")
             + line("M31 22.5 H43 M31 40.5 H43", GREY, 2.5),
    "gowitness": WINDOW + dot(32, 36, 6.5, AMBER) + dot(32, 36, 2.8, "#262B34"),
    "testssl": line("M24 30 V24 a8 8 0 0 1 16 0 V30", WHITE, 3.5) + bar(18, 29, 28, 20, WHITE, 4) + line("M25.5 39 L30.5 43.5 L39 34.5", "#C96F08", 3.5),
    "katana": line("M18 46 L46 18", AMBER, 4) + dot(18, 46, 4.5) + line("M32 46 H46 V32 M18 32 V18 H32", WHITE),
    "ffuf": line("M14 23 H29 L35 41 H50 M14 41 H29 L35 23 H50", WHITE) + line("M46 18.5 L50.5 23 L46 27.5 M46 36.5 L50.5 41 L46 45.5", AMBER),
    "gobuster": shape(FOLDER) + ring(32, 34, 6, "#C96F08", 3) + line("M36.5 38.5 L40 42", "#C96F08", 3.5),
    "dirsearch": shape("M14 16 H24 L27 19 H34 V28 H14 Z") + shape("M32 34 H40 L43 37 H50 V48 H32 Z", AMBER) + line("M20 28 V41 H31", WHITE, 2.5),
    "nuclei": f'<g fill="none" stroke="{WHITE}" stroke-width="2.5"><ellipse cx="32" cy="32" rx="19" ry="7.5"/><ellipse cx="32" cy="32" rx="19" ry="7.5" transform="rotate(60 32 32)"/>'
              '<ellipse cx="32" cy="32" rx="19" ry="7.5" transform="rotate(120 32 32)"/></g>' + dot(32, 32, 5, AMBER),
    "whatweb": GLOBE + dot(43, 43, 10, "#262B34") + line("M39.6 39.8 a3.6 3.6 0 1 1 5 3.3 C43.4 43.7 43.2 44.4 43.2 45.4", AMBER, 3) + dot(43.2, 50, 1.9, AMBER),
    "wafw00f": shape(SHIELD) + line("M19 28 H45 M20 37 H44 M32 19 V28 M25 28 V37 M39 28 V37 M32 37 V47", "#C96F08", 2.5),
    "arjun": ring(32, 32, 16) + ring(32, 32, 8, width=2.5) + dot(32, 32, 3) + line("M33 31 L48 16 M43 15 V21 H49", AMBER),
    # Validate
    "zaproxy": shape("M36 12 L18 35 H30 L27 52 L46 28 H34 Z", AMBER),
    "dalfox": line("M24 21 L13 32 L24 43 M40 21 L51 32 L40 43") + line("M35.5 18 L28.5 46", AMBER, 3.5),
    "sqlmap": shape("M17 20 V44 C17 51 47 51 47 44 V20 Z") + f'<ellipse cx="32" cy="20" rx="15" ry="5.5" fill="{AMBER}"/>' + line("M19 31 C23 34.5 41 34.5 45 31 M19 39 C23 42.5 41 42.5 45 39", DARK, 2.5),
    "msfconsole": line(SHIELD) + line("M25 25 L31 31.5 L25 38 M33 38.5 H39", AMBER, 3.5),
    # Crack
    "john": ring(23, 32, 8.5, WHITE, 4) + line("M31.5 32 H50 M50 32 V40 M43 32 V38", AMBER, 4),
    "hashcat": line("M27 15 L22 49 M42 15 L37 49", WHITE, 3.5) + line("M16.5 26 H49 M15 38 H47.5", AMBER, 3.5),
}


def tools():
    return {f"valcon-tool-{name}": tile(drawing) for name, drawing in TOOLS.items()}
