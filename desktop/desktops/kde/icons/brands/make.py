#!/usr/bin/env python3
"""Fetch the official icons of programs by others and write them as NAME.png or NAME.svg beside this file.

usage: make.py [NAME ...]        needs Pillow; the results are in git, so a build does not run this

Nothing is drawn here. "tile" puts a mark that is black on nothing, and so invisible on a dark desktop,
on a white tile. "corners" rounds the corners of a picture that fills its whole square. A crop is
(left, top, right, bottom) in pixels of the original: many projects have only a wide logo with the
name in it, which nobody can read at the size of an icon. README.md has the licenses.
"""
import hashlib
import io
import pathlib
import re
import sys
import urllib.request

HERE = pathlib.Path(__file__).parent
RAW, AVATAR = "https://raw.githubusercontent.com/", "https://avatars.githubusercontent.com/u/"
SIZE = 256
EDGE, RADIUS = round(SIZE * 6 / 64), round(SIZE * 11 / 64)      # as large as the tile of Valcon's own icons

# name: address, SHA-256 of the original, how it becomes an icon, crop
BRANDS = {
    "amass": (AVATAR + "128647419", "d9fe90bbadfc93e4317d01e396692bdfb38d765dcf63d181306080af5b954747", "corners", None),
    "arjun": ("https://image.ibb.co/c618nq/arjun.png", "c8fb1608f77ec6e1504aff20a434b7dea5b25f4a8ab371ffe4ac80a83edb3923", "plain", None),
    "bloodhound": (RAW + "SpecterOps/BloodHound/main/cmd/ui/public/img/BHCE_Vertical_RedField.svg", "8f3be15d32d0df160718edcddda03c7b13280507209cc31808784d4ac7ce7831", "hound", None),
    "caido": (RAW + "caido/caido/main/brand/svg/logo.svg", "2a32cf6ca239682c85a5624da86428c981dcdf3186e45231375ab04c659dbb25", "svg", None),
    "dalfox": (RAW + "hahwul/dalfox/main/docs/static/icons/favicon.svg", "192c402c3bc888899d152a392328b23699dd66b925c287767889cf3b8d04f57d", "svg", None),
    "dirsearch": (RAW + "maurosoria/dirsearch/HEAD/static/logo.png", "7845c53e56eee05b2873231dd0f064cab5cce1fa6af7d22a8d0cca5a340b822f", "tile", (0, 0, 500, 483)),
    "dnsx": (RAW + "projectdiscovery/dnsx/main/static/dnsx-logo.png", "abdf7c5ef50e7d740b96aad5a151b9ac75700de029a681a6b3dc6b51efe45b7d", "tile", (496, 88, 696, 288)),
    "ffuf": (RAW + "ffuf/ffuf/HEAD/_img/ffuf_running_250.png", "90ad5c40493f0660374d6c63129edef885349a5ba9eac8a10c36df8908b9b69f", "plain", None),
    "fingerprintx": (RAW + "praetorian-inc/fingerprintx/HEAD/static/fingerprintx-logo.png", "de374b36d8acc04b72968b325e8a8e6c9ef5e307fd08ab845355163163b3eefa", "tile", (0, 0, 738, 973)),
    "gitleaks": (AVATAR + "90395851", "b4e3090c4c827164757dc706173a4193ee0f5879a20f9acf5237d6487dd12f18", "corners", None),
    "gowitness": ("https://avatars.githubusercontent.com/sensepost?s=460", "c17476c37b1b6fee3a2293114765d9efdfda08e423929dfd59c0ba232ae73031", "corners", None),
    "hashcat": ("https://avatars.githubusercontent.com/hashcat?s=460", "a52452c2bf16eefb5b0a22c163c65b0cb7ff1ab67b582baf82f20ebddc394308", "corners", (12, 12, 116, 116)),
    "httpx": (RAW + "projectdiscovery/httpx/HEAD/static/httpx-logo.png", "4dc5206927fe161f6f2bb22d21326c0518dc3d5cb655fda1739b30b6bd29dec9", "tile", (432, 20, 596, 184)),
    "john": (RAW + "openwall/john-packages/main/deploy/metadata/com.openwall.John.png", "59d05f1db2cd0d439d710a59d2ce8ab14479f85f064a5314fd9ddf586a2c0faa", "plain", None),
    "katana": ("https://user-images.githubusercontent.com/8293321/196779266-421c79d4-643a-4f73-9b54-3da379bbac09.png", "1f84ccf74eb6c4e5a96d69ab2054998ca0661a04c4e212e046874510b07ad11b", "tile", (262, 0, 364, 392)),
    "maltego": (AVATAR + "38536994", "589d645ffbc4d289014b67519f922b88fb7ac917551a7f715b783f6e5e64f684", "plain", None),
    "msfconsole": (RAW + "rapid7/metasploit-framework/master/docs/assets/images/favicon.png", "073bc6a9518af5d6f95c04194bdd97c89c245eea7be92103768a2ecd6d510915", "plain", None),
    "naabu": (RAW + "projectdiscovery/naabu/HEAD/static/naabu-logo.png", "93ff80298ab348becad6d88c882d1ec61d993980c9e4027439629ddc72aef406", "tile", (0, 0, 128, 90)),
    "netexec": (RAW + "Pennyw0rth/NetExec/main/nxc/data/nxc.ico", "abfaa175e810f8c9d7f0299dcbbb1e9e35771090a9952317c555f4c26dc2bf7d", "plain", None),
    "nmap": (RAW + "nmap/nmap/HEAD/zenmap/zenmapCore/data/pixmaps/zenmap.png", "7a0a76da0786df3c1952f656ece2b876d961f952077fb4324bf753e9b031d516", "plain", None),
    "nuclei": (RAW + "projectdiscovery/nuclei/HEAD/static/nuclei-logo.png", "5ae110d61d22c8d4110c86c8e29924628620bfaa3acb0d6dd10b263b6f85df04", "tile", (0, 0, 97, 91)),
    "sqlmap": ("https://avatars.githubusercontent.com/sqlmapproject?s=460", "9e187cadbe79ce3d44024966ee9728032bbc38fac5fb0b7d5a0393a23a0f3dc1", "corners", None),
    "subfinder": (RAW + "projectdiscovery/subfinder/main/static/subfinder-logo.png", "b0359788df92645643107e4c50e83163f65b16c7bd52c4f601d40b48c031abf8", "tile", (0, 0, 98, 90)),
    "wafw00f": ("https://avatars.githubusercontent.com/EnableSecurity?s=460", "ca190e31fa3a13ef6eac112ee187e015464e08dac8c1977e7cb121226b12cf25", "corners", None),
    "whatweb": (RAW + "urbanadventurer/WhatWeb/HEAD/icons/whatweb_icon256x256.png", "429e945459ea186d956e58104531d74836c9c0831973f53b19ddf6a011618d8e", "plain", None),
    "zaproxy": (RAW + "zaproxy/zaproxy/main/zap/src/main/resources/resource/zap1024x1024.png", "320c27fe64bd38b8feb818bdd4c07dbcf88a34ca4a4f2dcebc8670ffbaa471f6", "plain", None),
}


def rounded(size):
    from PIL import Image, ImageDraw
    mask = Image.new("L", (size * 4, size * 4))
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size * 4 - 1, size * 4 - 1), RADIUS * 4, fill=255)
    return mask.resize((size, size), Image.Resampling.LANCZOS)


def picture(data, way, crop):
    from PIL import Image
    image = Image.open(io.BytesIO(data)).convert("RGBA")
    if crop:
        image = image.crop(crop)
    if box := image.getbbox():
        image = image.crop(box)
    inner = SIZE - 2 * EDGE
    room = {"tile": round(inner * .74), "corners": inner, "plain": inner + EDGE}[way]
    scale = room / max(image.size)
    image = image.resize([max(1, round(side * scale)) for side in image.size], Image.Resampling.LANCZOS)
    icon = Image.new("RGBA", (SIZE, SIZE))
    if way != "plain":
        ground = Image.new("RGBA", (inner, inner), "white")
        ground.alpha_composite(image, ((inner - image.width) // 2, (inner - image.height) // 2))
        icon.paste(ground, (EDGE, EDGE), rounded(inner))
    else:
        icon.alpha_composite(image, ((SIZE - image.width) // 2, (SIZE - image.height) // 2))
    out = io.BytesIO()
    icon.save(out, "PNG", optimize=True)
    return out.getvalue()


def hound(data):
    """BloodHound's own tile without the letters of its name, which are the short paths. The hound itself is one long path."""
    text = re.sub(r"<path[^>]*?/>\n?", lambda path: path[0] if len(path[0]) > 20000 else "", data.decode())
    head, rest = text.split("<svg", 1)
    rest = rest.split(">", 1)[1].replace('rx="10"', 'rx="100"').replace("<path", '<path transform="translate(0 45)"')
    return f'{head}<svg width="64" height="64" viewBox="-67 -67 634 634" fill="none" xmlns="http://www.w3.org/2000/svg">{rest}'.encode()


def main():
    for name in sys.argv[1:] or BRANDS:
        address, digest, way, crop = BRANDS[name]
        with urllib.request.urlopen(address, timeout=60) as answer:
            data = answer.read()
        if hashlib.sha256(data).hexdigest() != digest:
            sys.exit(f"{name}: {address} has changed. Look at the new picture and its license, then change its SHA-256.")
        if way in ("svg", "hound"):
            (HERE / f"{name}.svg").write_bytes(hound(data) if way == "hound" else data)
        else:
            (HERE / f"{name}.png").write_bytes(picture(data, way, crop))
        print(name)


if __name__ == "__main__":
    main()
