"""Online shooters: which ones run on Linux with their makers' own anti-cheat, and which ones refuse it.

This changes with a game's updates. It was taken from https://www.gamingonlinux.com/anticheat and
https://areweanticheatyet.com in December 2026. Look there again before you change it.
"""
PROTON, LINUX = "Through Proton", "Made for Linux"
NEEDS_NEWEST = "Through Proton Experimental, which you choose for it in Steam, under Properties, Compatibility"
RUN = [  # the name, its number in Steam, and how it runs
    ("Counter-Strike 2", 730, LINUX),
    ("Team Fortress 2", 440, LINUX),
    ("ARC Raiders", 1808500, NEEDS_NEWEST),
    ("THE FINALS", 2073850, NEEDS_NEWEST),
    ("Marvel Rivals", 2767030, PROTON),
    ("HELLDIVERS 2", 553850, PROTON),
    ("Halo Infinite", 1240440, PROTON),
    ("Halo: The Master Chief Collection", 976730, PROTON),
    ("Hunt: Showdown 1896", 594650, PROTON),
    ("Hell Let Loose", 686810, PROTON),
    ("Squad", 393380, PROTON),
    ("Insurgency: Sandstorm", 581320, PROTON),
    ("DayZ", 221100, PROTON),
    ("Arma Reforger", 1874880, PROTON),
    ("Off The Grid", 3659280, PROTON),
]
REFUSE = ["Valorant", "the newer Call of Duty games", "Battlefield 6", "Apex Legends", "PUBG", "Rainbow Six Siege", "Destiny 2", "Rust",
          "Escape from Tarkov"]
LISTS = ("https://www.gamingonlinux.com/anticheat", "https://www.protondb.com/")


def page(number):
    """The game's page in Steam, where the user gets it."""
    return f"steam://store/{number}"
