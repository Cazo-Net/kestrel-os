#!/usr/bin/env python3
"""A pretended network scanner that speaks eSCL (AirScan), for tests without one.

    net_scanner.py PORT PICTURE.jpg...

The pictures are the sheets in its feeder. On the glass lies the first one. sane-airscan finds it with a line such as
"Lab scanner" = http://127.0.0.1:PORT/eSCL, eSCL
under [devices] in /etc/sane.d/airscan.conf.
"""
import http.server
import pathlib
import struct
import sys

SPACES = 'xmlns:pwg="http://www.pwg.org/schemas/2010/12/sm" xmlns:scan="http://schemas.hp.com/imaging/escl/2011/05/03"'


def size(picture):
    """(width, height) of a JPEG."""
    data, at = picture.read_bytes(), 2
    while not 0xC0 <= data[at + 1] <= 0xC3:
        at += 2 + struct.unpack(">H", data[at + 2:at + 4])[0]
    return struct.unpack(">HH", data[at + 5:at + 9])[::-1]


def capabilities(width, height):
    caps = f"""<scan:MinWidth>16</scan:MinWidth><scan:MaxWidth>{width}</scan:MaxWidth><scan:MinHeight>16</scan:MinHeight><scan:MaxHeight>{height}</scan:MaxHeight>
<scan:MaxScanRegions>1</scan:MaxScanRegions><scan:SettingProfiles><scan:SettingProfile><scan:ColorModes><scan:ColorMode>RGB24</scan:ColorMode></scan:ColorModes>
<scan:DocumentFormats><pwg:DocumentFormat>image/jpeg</pwg:DocumentFormat><scan:DocumentFormatExt>image/jpeg</scan:DocumentFormatExt></scan:DocumentFormats>
<scan:SupportedResolutions><scan:DiscreteResolutions><scan:DiscreteResolution><scan:XResolution>300</scan:XResolution><scan:YResolution>300</scan:YResolution>
</scan:DiscreteResolution></scan:DiscreteResolutions></scan:SupportedResolutions></scan:SettingProfile></scan:SettingProfiles>"""
    return f"""<?xml version="1.0" encoding="UTF-8"?><scan:ScannerCapabilities {SPACES}><pwg:Version>2.6</pwg:Version>
<pwg:MakeAndModel>Acme Office 200</pwg:MakeAndModel><scan:Platen><scan:PlatenInputCaps>{caps}</scan:PlatenInputCaps></scan:Platen>
<scan:Adf><scan:AdfSimplexInputCaps>{caps}</scan:AdfSimplexInputCaps><scan:FeederCapacity>50</scan:FeederCapacity>
<scan:AdfOptions><scan:AdfOption>DetectPaperLoaded</scan:AdfOption></scan:AdfOptions></scan:Adf></scan:ScannerCapabilities>"""


class Scanner(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    pages, jobs = [], {}

    def answer(self, code, body=b"", kind="text/xml", **more):
        self.send_response(code)
        for name, value in ({"Content-Type": kind, "Content-Length": len(body)} | more).items():
            self.send_header(name, str(value))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.rstrip("/")
        if path.endswith("ScannerCapabilities"):
            self.answer(200, capabilities(*size(self.pages[0])).encode())
        elif path.endswith("ScannerStatus"):
            self.answer(200, f'<?xml version="1.0"?><scan:ScannerStatus {SPACES}><pwg:Version>2.6</pwg:Version><pwg:State>Idle</pwg:State>'
                             '<scan:AdfState>ScannerAdfLoaded</scan:AdfState></scan:ScannerStatus>'.encode())
        elif path.endswith("NextDocument") and self.jobs.get(path.split("/")[-2]):
            self.answer(200, self.jobs[path.split("/")[-2]].pop(0).read_bytes(), "image/jpeg")
        else:
            self.answer(404)

    def do_POST(self):
        asked = self.rfile.read(int(self.headers["Content-Length"]))
        name = str(len(self.jobs) + 1)
        self.jobs[name] = list(self.pages) if b"Feeder" in asked else self.pages[:1]
        self.answer(201, Location=f"/eSCL/ScanJobs/{name}")

    def do_DELETE(self):
        self.jobs.pop(self.path.rstrip("/").split("/")[-1], None)
        self.answer(200)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    Scanner.pages = [pathlib.Path(name) for name in sys.argv[2:]]
    http.server.ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Scanner).serve_forever()
