"""The client's report as a PDF, in the tester's own branding.

It holds only what the records hold: the scope, the findings that the tester confirmed, the
hosts, and the commands that ran. An issue that nobody confirmed appears as a number only.
"""
import datetime
import re
from html import escape
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat, QTextOption

from valcon_ai.engagement import SEVERITIES
from valcon_ai.text import clean, line

from . import findings
from .look import SEVERITY
from .map import STATES
from .recon import SHOWN_PORTS, STAGES, sort_name

DPI = 144
WIDE, HIGH = 210 / 25.4 * DPI, 297 / 25.4 * DPI     # A4
EDGE, TOP, BOTTOM = 22 / 25.4 * DPI, 25 / 25.4 * DPI, 22 / 25.4 * DPI
INK, MUTED, RULE = "#1f1c18", "#665c50", "#ddd5c9"
SECTIONS = ("Summary", "Scope", "Findings", "How it was tested", "Limits", "Hosts", "What was run")
MEANINGS = {    # what a severity says, and how soon to act
    "critical": ("Someone on the internet can take over a system or read sensitive data, with little effort.", "At once. Check whether someone has used it already"),
    "high": ("It can do serious harm, but needs more effort or one more step.", "Within days"),
    "medium": ("The harm is limited, or it takes special conditions.", "Within weeks"),
    "low": ("Little harm by itself. It helps with other attacks.", "With the next planned work"),
    "info": ("Not a weakness by itself, but good to know.", "No date")}
DEPTHS = {"quick": "The checks looked for exposed files, unsafe settings and weaknesses that are being exploited now, of medium severity or higher, "
                   "and for services that anyone can use without a login.",
          "full": "The checks were the full set, for all severities."}

RIGHT_TO_LEFT = re.compile("[\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufefc]")
SHAPED = re.compile("\\w?[\u0300-\u1fff\u200c\u200d\ua000-\ufffd]+")      # all scripts from Greek on, and accents that are characters of their own
MIRRORED = re.compile(SHAPED.pattern + r"|[()\[\]{}<>«»]")      # shaping also turns the brackets around between such words


def text(value, limit=300):
    return escape(line(value, limit))


def block(value):
    """Paragraphs. Each finds its own direction, so an English one after an Arabic one starts at the left."""
    parts = re.split(r"\n{2,}", escape(clean(value).strip()))
    return "".join(f"<p>{part.replace(chr(10), '<br>')}</p>" for part in parts)


def code(value):
    """Text letter by letter, with the spaces at the start of its lines."""
    lines = [escape(x.expandtabs(4)) for x in clean(value).strip("\n").split("\n")]
    lines = ["&nbsp;" * (len(x) - len(x.lstrip(" "))) + x.lstrip(" ") for x in lines]
    return f"<p style='font-family:JetBrains Mono, monospace; font-size:8pt; background-color:#f4efe8'>{'<br>'.join(lines)}</p>"


def table(heads, rows, widths):
    out = "<table width='100%' cellspacing='0' cellpadding='5' style='margin-top:8px; margin-bottom:8px'>"
    if any(heads):
        out += "<thead><tr>" + "".join(f"<td style='color:{MUTED}; border-bottom:1px solid {MUTED}'>{h}</td>" for h in heads) + "</tr></thead>"
    for row in rows:
        out += "<tr>" + "".join(f"<td width='{w}%' style='border-bottom:1px solid {RULE}'>{c}</td>" for c, w in zip(row, widths)) + "</tr>"
    return out + "</table>"


def chip(severity):
    fill, ink = SEVERITY[severity]
    return f"<span style='background-color:{fill}; color:{ink}; font-weight:600'>&nbsp;{severity.capitalize()}&nbsp;</span>"


def number(n, thing):
    return f"{n:,} {thing}{'' if n == 1 else 's'}"


def was_tested(recon, name):
    """Whether its ports were looked for: True, "in part" if that step did not end well, or False."""
    h = recon.hosts[name]
    if not (h["chosen"] and h["state"] == "live" and "ports" in recon.done):
        return False
    return True if recon.done["ports"] == "done" else "in part"


def tested(recon):
    """What the scan covered, in words. An approved network counts as one, because its hosts are listed by themselves."""
    names = [n for n in recon.hosts if was_tested(recon, n)]
    networks = sum(bool(recon.hosts[n].get("network")) for n in names)
    parts = [number(len(names) - networks, "host")] if len(names) > networks or not networks else []
    part = " in part" if names and any(was_tested(recon, n) == "in part" for n in names) else ""
    return " and ".join(parts + ([number(networks, "network")] if networks else [])) + part


def day(when):
    return f"{when.day} {when:%B %Y}"


def period(space, recon):
    """When the test took place, from the first run to the last."""
    runs = [r for r in space.runs() if r["targets"]]
    times = [datetime.datetime.fromisoformat(r[k]) for r in runs for k in ("started", "ended") if r.get(k)] or \
            [datetime.datetime.fromisoformat(recon.started) if recon.started else datetime.datetime.now()]
    first, last = day(min(times)), day(max(times))
    return first if first == last else f"{first} to {last}"


def shown(space):
    return [findings.printed(f) for f in findings.ranked(space)]


def draft(space, recon):
    """A summary made from the records alone, for a tester who has not written one."""
    found = shown(space)
    out = f"We tested {tested(recon)} for {line(space.scope.client)}. Dates of the test: {period(space, recon)}."
    if not found:
        return out + " We did not confirm any findings."
    counts = [(k, sum(f["severity"] == k for f in found)) for k in SEVERITIES]
    out += f" We confirmed {number(len(found), 'finding')}: " + ", ".join(f"{n} {k}" for k, n in counts if n) + "."
    still = [f for f in found if not f.get("fixed")]
    if len(still) < len(found):
        out += f" When we tested again, {len(found) - len(still) if still else 'all'} of them {'was' if len(found) - len(still) == 1 and still else 'were'} fixed."
    if not still:
        return out
    first = still[0]
    out += f"\n\nStart with this one: {first['title'].rstrip('.')} ({first['target']})."
    if first["impact"].strip():
        out += " " + first["impact"].strip().split("\n")[0]
    return out


def totals(found):
    """A row of tiles with the number of findings of each severity."""
    cells = ""
    for k in SEVERITIES:
        n = sum(f["severity"] == k for f in found)
        fill, ink = SEVERITY[k] if n else ("#f4efe8", MUTED)
        cells += (f"<td width='20%' align='center' style='background-color:{fill}; color:{ink}'>"
                  f"<span style='font-size:20pt; font-weight:600'>{n}</span><br>{k.capitalize()}</td>")
    return f"<table width='100%' cellspacing='4' cellpadding='7' style='margin-top:8px; margin-bottom:8px'><tr>{cells}</tr></table>"


def places(f):
    return [f["target"], *f.get("also", [])]


def status(f):
    if not f.get("fixed"):
        return "Open"
    return f"Fixed. Tested again on {day(datetime.datetime.fromisoformat(f['fixed']))}"


def full(f, shots):
    """One finding with all that the tester wrote about it."""
    where = places(f)
    out = [f"<h2>F{f['id']}. {text(f['title'])}</h2><p>{chip(f['severity'])} &nbsp; {text(where[0])}"
           + (f"<br><span style='color:{MUTED}'>{text(status(f))}</span>" if f.get("fixed") else "") + "</p>"]
    if len(where) > 1:
        out.append("<h3>Also found at</h3><p>" + "<br>".join(text(w, 500) for w in where[1:]) + "</p>")

    def part(name, key, shape=block):
        if f.get(key, "").strip():
            out.append(f"<h3>{name}</h3>{shape(f[key])}")
    part("What is wrong", "about")
    part("Why it matters", "impact")
    part("How to repeat it", "steps")
    if f["evidence"]:
        out.append(f"<h3>What the scan recorded, in run {int(f['run'])}</h3>{code(f['evidence'])}")
    part("Proof", "proof", code)
    for n in f.get("pictures", []):
        name, w, h = shots[n]
        size = min((WIDE - 2 * EDGE) / w, HIGH * .42 / h, 1.5)
        out.append(f"<p><img src='{name}' width='{round(w * size)}' height='{round(h * size)}'></p>")
    part("How to fix it", "fix")
    part("References", "refs")
    return "".join(out)


def body(space, recon, summary, brand, shots=None, pages=None):
    """The report after its cover, as the HTML that QTextDocument understands. pages says where each finding is, once that is known."""
    s, found, pages = space.scope, shown(space), pages or {}
    still = [f for f in found if not f.get("fixed")]
    again = len(still) < len(found)
    out = ["<h1>Summary</h1>", block(summary) if summary.strip() else ""]
    if found:
        if again:
            out.append("<h3>Still open after the second test</h3>")
        rows = [[f"F{f['id']}", text(f["title"]) + (f"<br><span style='color:{MUTED}'>Fixed</span>" if f.get("fixed") else ""),
                 text(f["target"]) + (f"<br>and {number(len(places(f)) - 1, 'other place')}" if f.get("also") else ""), chip(f["severity"]), str(pages.get(f["id"], ""))] for f in found]
        out += [totals(still), "<h2>What to fix first</h2>", table(["", "Finding", "Where", "Severity", "Page"], rows, [7, 37, 34, 14, 8])]
    else:
        out.append("<p>No findings were confirmed during this test. That does not prove that the systems are secure.</p>")
    waiting = sum(not i["reported"] for i in recon.issues)
    if waiting:
        out.append(f"<p style='color:{MUTED}'>The scanner reported {waiting} more result{'s' if waiting > 1 else ''} that the tester "
                   "did not confirm. They are not in this report.</p>")

    out += ["<h1>Scope</h1>", "<p>Only these targets were approved for the test.</p>"]
    rows = [["Client", text(s.client)], ["Written permission", text(s.authorisation)], ["Approved", text(", ".join(s.targets), 3000)]]
    if s.exclude:
        rows.append(["Excluded", text(", ".join(s.exclude), 3000)])
    if s.start or s.end:
        rows.append(["Approved dates", f"{day(s.start) if s.start else 'any'} to {day(s.end) if s.end else 'any'}"])
    rows.append(["Tested", period(space, recon)])
    out.append(table(["", ""], rows, [26, 74]))

    if found:
        out.append("<h1>Findings</h1>")
    out += [full(f, shots or {}) for f in found]

    out.append("<h1>How it was tested</h1>")
    did = [x for x in STAGES if recon.done.get(x.key) == "done"]
    if did:
        out += ["<p>Programs did these steps, in this order:</p>",
                table(["Step", "Program", "What it does"], [[x.title, x.tool, x.does[:1].upper() + x.does[1:] + "."] for x in did], [18, 20, 62])]
    if recon.asked:
        ports, depth, *more = recon.asked
        done = [x.key for x in did]
        words = [f"On each host, the {int(ports):,} most common TCP ports were tried{", and those of common databases and control panels" if more else ""}."] if "ports" in done else []
        words += [DEPTHS[depth]] if "checks" in done and depth in DEPTHS else []
        out.append(f"<p>{' '.join(words)}</p>" if words else "")
    if found:
        own = sum(not f["run"] for f in found)
        by_hand = f" {own} of them {'was' if own == 1 else 'were'} found by hand." if own else ""
        out.append(f"<p>The tester confirmed every finding.{by_hand}</p>")
        out += ["<h2>What the severities mean</h2>", "<p>The tester chose the severity of each finding. The times are suggestions.</p>",
                table(["Severity", "Meaning", "When to fix it"], [[chip(k), *MEANINGS[k]] for k in SEVERITIES], [15, 53, 32])]

    out.append("<h1>Limits</h1><p>This report describes the systems as they were when the runs below took place. Automated checks find known "
               "weaknesses only, and checks that are known to crash a service, change something or log in with default passwords were left out. UDP ports were not scanned.</p>")
    unfinished = [f"{title}: {why}" for title, why in recon.unfinished()]
    many = [n for n in sorted(recon.hosts, key=sort_name) if recon.hosts[n].get("many")]
    if many:
        unfinished.append(f"Ports: {', '.join(many[:20])}{f' and {len(many) - 20} more' if len(many) > 20 else ''} answered on {SHOWN_PORTS} ports or more, "
                          "as a firewall does that answers for all of them. Only the first ones were looked at")
    if unfinished:
        out.append(f"<p><b>Not complete.</b> {text('; '.join(unfinished), 1500)}. There may be more to find.</p>")

    out += ["<h1>Hosts</h1>", "<p>Every approved host that the test found.</p>"]
    rows = []
    for name in sorted(recon.hosts, key=sort_name):
        h = recon.hosts[name]
        done = was_tested(recon, name)
        state = "Tested in part" if done == "in part" else "Tested" if done else "Not tested" if h["state"] == "live" else STATES[h["state"]]
        ports = text(", ".join(sorted(h["ports"], key=int))) or ("Listed by host" if h.get("network") else "None found")
        rows.append([text(name), state, ports + (" and more" if h.get("many") else "") if done else ""])
    out.append(table(["Host", "State", "Open ports"], rows, [45, 30, 25]))

    out += ["<h1>What was run</h1>", "<p>Times are the tester's local time. The full output of each run is kept with the tester.</p>"]
    rows = [[str(r["run"]), text(r["started"][:16].replace("T", " ")), text(Path(r["command"][0]).name), str(len(r["targets"])), "Completed" if r["result"] == "exit 0" else text(r["result"])]
            for r in space.runs() if r["targets"]]
    out.append(table(["Run", "Started", "Tool", "Targets", "Result"], rows, [8, 26, 26, 14, 26]))
    return "".join(out)


def cover(p, space, recon, brand, logo, contents):
    accent = QColor(brand["colour"])
    p.fillRect(QRectF(0, 0, 10, HIGH), accent)
    y = TOP * 1.6
    if logo:
        size = logo.size().scaled(330, 130, Qt.AspectRatioMode.KeepAspectRatio)
        p.drawImage(QRectF(EDGE, y, size.width(), size.height()), logo)
    elif brand["company"]:
        write(p, EDGE, y, brand["company"], 17, INK, True)
    y = HIGH * .36
    y = write(p, EDGE, y, "Security test report", 30, INK, True)
    y = write(p, EDGE, y + 14, space.scope.client, 18, brand["colour"], True)
    y = write(p, EDGE, y + 30, day(datetime.date.today()), 11, MUTED)
    y = write(p, EDGE, y, f"Tested {period(space, recon)}", 11, MUTED) + 34
    for name, page in contents:
        write(p, EDGE, y, str(page), 10, MUTED)
        y = write(p, EDGE + 40, y, name, 10, INK)
    y = HIGH - BOTTOM * 4.4
    for part in (brand["company"], brand["tester"], brand["contact"]):
        if part:
            y = write(p, EDGE, y, part, 11, INK if part == brand["company"] else MUTED, part == brand["company"])
    write(p, EDGE, HIGH - BOTTOM * 1.4, f"Confidential. For {line(space.scope.client, 80)} only.", 9, MUTED)


def plain_shapes(font):
    """Without joined shapes such as the one for //, which cannot be copied out of the PDF as text."""
    font.setStyleStrategy(QFont.StyleStrategy.PreferNoShaping)
    return font


def shape(doc):
    """Turn shaping on again for the words that need it: without it, the letters of Arabic or Hindi stand apart."""
    how = QTextCharFormat()
    how.setFontStyleStrategy(QFont.StyleStrategy.PreferDefault)
    b = doc.begin()
    while b.isValid():
        words = b.text()
        for m in (MIRRORED if RIGHT_TO_LEFT.search(words) else SHAPED).finditer(words):
            start, end = (b.position() + len(words[:i].encode("utf-16-le")) // 2 for i in m.span())     # Qt counts an emoji as two
            cursor = QTextCursor(doc)
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(how)
        b = b.next()


def write(p, x, y, value, size, colour, bold=False):
    f = QFont("Inter") if SHAPED.search(line(value)) else plain_shapes(QFont("Inter"))
    f.setPointSizeF(size)
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    p.setFont(f)
    p.setPen(QColor(colour))
    room = QRectF(x, y, WIDE - 2 * EDGE, HIGH)
    flags = Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap
    box = p.boundingRect(room, flags, line(value, 200))
    p.drawText(room, flags, line(value, 200))
    return y + box.height() + 4


def headings(doc):
    b = doc.begin()
    while b.isValid():
        if b.blockFormat().headingLevel():
            yield b
        b = b.next()


def keep_together(doc, high):
    """Start a finding or a section on a new page where it would otherwise be cut in two, and never leave a heading alone at the end of a page."""
    place = lambda b: doc.documentLayout().blockBoundingRect(b)
    heads = list(headings(doc))
    large = [b for b in heads if b.blockFormat().headingLevel() < 3]
    ends = {}
    skip = None     # the heading that stays with the one before
    for i, head in enumerate(large):
        after = i + 1
        joined = after < len(large) and large[after] == head.next()      # "Findings" stays with the first one
        after += joined
        ends[head.position()] = large[after] if after < len(large) else None, joined
    for head in heads:
        start = place(head).top()
        if head == skip:
            continue
        if head.blockFormat().headingLevel() < 3:
            after, joined = ends[head.position()]
            room = (place(after).top() if after else doc.size().height()) - start
            if room > high * .6:
                room = 230 + (place(head.next()).top() - start if joined else 0)      # too long to keep whole, so only its beginning
            skip = head.next() if joined else None
        else:
            first = place(head.next())
            room = first.top() + min(first.height(), 40) - start
        if start % high > 1 and start // high != (start + room - 1) // high:
            how = head.blockFormat()
            how.setPageBreakPolicy(QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
            QTextCursor(head).setBlockFormat(how)
            doc.markContentsDirty(0, doc.characterCount())      # laying out only the change loses text after it


def lay_out(out, html, brand, shots):
    """The document in pages. Each picture is there under its name."""
    doc = QTextDocument()
    doc.documentLayout().setPaintDevice(out)
    for (name, _w, _h), image in shots:
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), image)
    font = plain_shapes(QFont("Inter"))
    font.setPointSizeF(10)
    doc.setDefaultFont(font)
    how = QTextOption()
    how.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)      # an address has no spaces
    doc.setDefaultTextOption(how)
    doc.setDocumentMargin(0)
    doc.setDefaultStyleSheet(
        f"body {{ color: {INK}; }} h1 {{ color: {brand['colour']}; font-size: 17pt; font-weight: 600; margin-top: 30px; margin-bottom: 8px; }}"
        "h2 { font-size: 12.5pt; font-weight: 600; margin-top: 22px; margin-bottom: 4px; }"
        "h3 { font-size: 10pt; font-weight: 600; margin-top: 8px; margin-bottom: 0px; } p, td { font-size: 10pt; } p { margin-top: 4px; margin-bottom: 8px; }")
    doc.setHtml(f"<body>{html}</body>")
    shape(doc)
    high = HIGH - TOP - BOTTOM
    doc.setPageSize(QSizeF(WIDE - 2 * EDGE, high))
    keep_together(doc, high)
    where = [(b.text(), int(doc.documentLayout().blockBoundingRect(b).top() // high) + 2) for b in headings(doc)]      # the cover is page 1
    return doc, where


def make(space, recon, summary, brand, path=None):
    """Write the report and return its path. An existing report is never replaced."""
    logo = QImage(brand["logo"]) if brand["logo"] else None
    if logo is not None and logo.isNull():
        raise ValueError("The logo cannot be read as an image.")
    shots = {}      # name in the client's folder: (name in the document, width, height), and the picture
    for n in dict.fromkeys(n for f in findings.every(space) for n in f.get("pictures", [])):
        w, h, data = findings.pixels(space.folder / findings.PICTURES / Path(n).name)
        shots[n] = (f"shot-{len(shots)}", w, h), QImage(data, w, h, w * 3, QImage.Format.Format_RGB888).copy()
    n = 1
    while path is None:
        candidate = space.folder / f"report-{n}.pdf"
        path, n = (None if candidate.exists() else candidate), n + 1
    out = QPdfWriter(str(path))
    out.setResolution(DPI)
    out.setTitle(f"Security test report: {line(space.scope.client)}")
    out.setCreator("Valcon Recon")
    out.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait, QMarginsF()))

    names, pages = {n: about for n, (about, _) in shots.items()}, {}
    for _ in range(4):      # the first time shows on which page each finding is, and writing that down can move them
        before = pages
        doc, where = lay_out(out, body(space, recon, summary, brand, names, pages), brand, shots.values())
        pages = {f["id"]: page for f in findings.every(space) for name, page in where if name.startswith(f"F{f['id']}. ")}
        if pages == before:
            break
    wide, high = WIDE - 2 * EDGE, HIGH - TOP - BOTTOM

    p = QPainter()
    if not p.begin(out):
        raise OSError(f"{path} cannot be written")
    try:
        cover(p, space, recon, brand, logo, [(name, page) for name, page in where if name in SECTIONS])
        for page in range(doc.pageCount()):
            out.newPage()
            p.save()
            p.translate(EDGE, TOP - page * high)
            doc.drawContents(p, QRectF(0, page * high, wide, high))
            p.restore()
            write(p, EDGE, HIGH - BOTTOM * .62, f"{brand['company'] or 'Security test report'}   ·   {line(space.scope.client, 60)}", 8, MUTED)
            p.drawText(QRectF(EDGE, HIGH - BOTTOM * .62, wide, 30), Qt.AlignmentFlag.AlignRight, str(page + 2))
    finally:
        p.end()
    path.chmod(0o600)
    space.log("report", path=path.name, findings=len(space.findings()))
    return path
