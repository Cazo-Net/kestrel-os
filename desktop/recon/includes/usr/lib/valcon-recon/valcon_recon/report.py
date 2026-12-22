"""The client's report as a PDF, in the tester's own branding.

It holds only what the records hold: the scope, the findings that the tester confirmed, the
hosts, and the commands that ran. An issue that nobody confirmed appears as a number only.
"""
import datetime
from html import escape
from pathlib import Path

from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QTextCursor, QTextDocument, QTextFormat

from valcon_ai.engagement import SEVERITIES
from valcon_ai.text import clean, line

from .look import SEVERITY
from .map import STATES
from .recon import STAGES, sort_name

DPI = 144
WIDE, HIGH = 210 / 25.4 * DPI, 297 / 25.4 * DPI     # A4
EDGE, TOP, BOTTOM = 22 / 25.4 * DPI, 25 / 25.4 * DPI, 22 / 25.4 * DPI
INK, MUTED, RULE = "#1c2532", "#5b6878", "#d9dee5"


def text(value, limit=300):
    return escape(line(value, limit))


def block(value):
    return "<br>".join(escape(clean(value).strip()[:4000]).split("\n"))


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


def ranked(space):
    """The confirmed findings, the most serious first."""
    return sorted(space.findings(), key=lambda f: SEVERITIES.index(f["severity"]))


def was_tested(recon, name):
    h = recon.hosts[name]
    return h["chosen"] and h["state"] == "live" and "ports" in recon.done


def tested(recon):
    """What the scan covered, in words. An approved network counts as one, because its hosts are listed by themselves."""
    names = [n for n in recon.hosts if was_tested(recon, n)]
    networks = sum(bool(recon.hosts[n].get("network")) for n in names)
    parts = [number(len(names) - networks, "host")] if len(names) > networks or not networks else []
    return " and ".join(parts + ([number(networks, "network")] if networks else []))


def draft(space, recon):
    """A summary made from the records alone, for a tester who has not written one."""
    found = ranked(space)
    day = datetime.datetime.fromisoformat(recon.started) if recon.started else datetime.datetime.now()
    out = f"We tested {tested(recon)} for {line(space.scope.client)}. The test began on {day.day} {day:%B %Y}."
    if not found:
        return out + " We did not confirm any findings."
    counts = [(k, sum(f["severity"] == k for f in found)) for k in SEVERITIES]
    out += f" We confirmed {number(len(found), 'finding')}: " + ", ".join(f"{n} {k}" for k, n in counts if n) + "."
    first = found[0]
    return out + f"\n\nStart with this one: {first['title'].rstrip('.')} ({first['target']})."


def totals(found):
    """A row of tiles with the number of findings of each severity."""
    cells = ""
    for k in SEVERITIES:
        n = sum(f["severity"] == k for f in found)
        fill, ink = SEVERITY[k] if n else ("#eef1f5", MUTED)
        cells += (f"<td width='20%' align='center' style='background-color:{fill}; color:{ink}'>"
                  f"<span style='font-size:20pt; font-weight:600'>{n}</span><br>{k.capitalize()}</td>")
    return f"<table width='100%' cellspacing='4' cellpadding='7' style='margin-top:8px; margin-bottom:8px'><tr>{cells}</tr></table>"


def body(space, recon, summary, brand):
    """The report after its cover, as the HTML that QTextDocument understands."""
    s, found = space.scope, ranked(space)
    out = ["<h1>Summary</h1>", f"<p>{block(summary)}</p>" if summary.strip() else ""]
    if found:
        out += [totals(found), "<h2>What to fix first</h2>",
                table(["", "Finding", "Where", "Severity"],
                      [[str(i), text(f["title"]), text(f["target"]), chip(f["severity"])] for i, f in enumerate(found, 1)], [6, 46, 32, 16])]
    else:
        out.append("<p>No findings were confirmed during this test. That does not prove that the systems are secure.</p>")
    waiting = sum(not i["reported"] for i in recon.issues)
    if waiting:
        out.append(f"<p style='color:{MUTED}'>The scanner reported {waiting} more result{'s' if waiting > 1 else ''} that the tester "
                   "did not confirm. They are not in this report.</p>")

    out += ["<h1>Scope</h1>", "<p>Only these targets were approved, and Valcon refuses any other.</p>"]
    rows = [["Client", text(s.client)], ["Written permission", text(s.authorisation)], ["Approved", text(", ".join(s.targets), 3000)]]
    if s.exclude:
        rows.append(["Excluded", text(", ".join(s.exclude), 3000)])
    if s.start or s.end:
        rows.append(["Dates", f"{s.start or 'any'} to {s.end or 'any'}"])
    out.append(table(["", ""], rows, [26, 74]))

    if found:
        out.append("<h1>Findings</h1>")
    for i, f in enumerate(found, 1):
        out.append(f"<h2>{i}. {text(f['title'])}</h2><p>{chip(f['severity'])} &nbsp; {text(f['target'])}</p>")
        out.append(f"<p style='font-family:JetBrains Mono, monospace; font-size:8pt; background-color:#eef1f5'>{text(f['evidence'], 500)}</p>")
        out.append(f"<h3>Why it matters</h3><p>{block(f['impact'])}</p>" if f["impact"] else "")
        out.append(f"<h3>How to fix it</h3><p>{block(f['fix'])}</p>" if f["fix"] else "")

    out += ["<h1>Hosts</h1>", "<p>Every approved host that the test found.</p>"]
    rows = []
    for name in sorted(recon.hosts, key=sort_name):
        h = recon.hosts[name]
        done = was_tested(recon, name)
        state = "Tested" if done else "Not tested" if h["state"] == "live" else STATES[h["state"]]
        ports = text(", ".join(sorted(h["ports"], key=int))) or ("Listed by host" if h.get("network") else "None found")
        rows.append([text(name), state, ports if done else ""])
    out.append(table(["Host", "State", "Open ports"], rows, [45, 30, 25]))

    out += ["<h1>What was run</h1>", "<p>Times are the tester's local time. The full output of each run is kept with the tester.</p>"]
    rows = [[str(r["run"]), text(r["started"][:16].replace("T", " ")), text(Path(r["command"][0]).name), str(len(r["targets"])), "Completed" if r["result"] == "exit 0" else text(r["result"])]
            for r in space.runs() if r["targets"]]
    out.append(table(["Run", "Started", "Tool", "Targets", "Result"], rows, [8, 26, 26, 14, 26]))
    unfinished = [f"{x.title}: {recon.done.get(x.key, 'not run')}" for x in STAGES if recon.done.get(x.key) not in ("done", "nothing to do")]
    if unfinished:
        out.append(f"<p><b>Not complete.</b> {text('; '.join(unfinished), 1500)}. There may be more to find.</p>")
    out.append("<h1>Limits</h1><p>This report describes the systems as they were when the runs above took place. Automated checks find known "
               "weaknesses only, and checks that could crash a service or lock an account were left out.</p>")
    return "".join(out)


def cover(p, space, brand, logo):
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
    today = datetime.date.today()
    y = write(p, EDGE, y + 30, f"{today.day} {today:%B %Y}", 11, MUTED)
    y = HIGH - BOTTOM * 4.4
    for part in (brand["company"], brand["tester"], brand["contact"]):
        if part:
            y = write(p, EDGE, y, part, 11, INK if part == brand["company"] else MUTED, part == brand["company"])
    write(p, EDGE, HIGH - BOTTOM * 1.4, f"Confidential. For {line(space.scope.client, 80)} only.", 9, MUTED)


def plain_shapes(font):
    """Without joined shapes such as the one for //, which cannot be copied out of the PDF as text."""
    font.setStyleStrategy(QFont.StyleStrategy.PreferNoShaping)     # scripts that need shaping, such as Arabic, still get it
    return font


def write(p, x, y, value, size, colour, bold=False):
    f = plain_shapes(QFont("Inter"))
    f.setPointSizeF(size)
    f.setWeight(QFont.Weight.DemiBold if bold else QFont.Weight.Normal)
    p.setFont(f)
    p.setPen(QColor(colour))
    room = QRectF(x, y, WIDE - 2 * EDGE, HIGH)
    flags = Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap
    box = p.boundingRect(room, flags, line(value, 200))
    p.drawText(room, flags, line(value, 200))
    return y + box.height() + 4


def keep_together(doc, high):
    """Start a finding or a section on a new page where it would otherwise be cut in two."""
    top = lambda b: doc.documentLayout().blockBoundingRect(b).top()
    heads, b = [], doc.begin()
    while b.isValid():
        if b.blockFormat().headingLevel() in (1, 2):
            heads.append(b)
        b = b.next()
    i = 0
    while i < len(heads):
        head, after = heads[i], i + 1
        joined = after < len(heads) and heads[after] == head.next()      # "Findings" stays with the first one
        after += joined
        start = top(head)
        room = (top(heads[after]) if after < len(heads) else doc.size().height()) - start
        if room > high * .6:
            room = 160      # too long to keep whole, so only its beginning
        if start % high > 1 and start // high != (start + room - 1) // high:
            how = head.blockFormat()
            how.setPageBreakPolicy(QTextFormat.PageBreakFlag.PageBreak_AlwaysBefore)
            QTextCursor(head).setBlockFormat(how)
            doc.markContentsDirty(0, doc.characterCount())      # laying out only the change loses text after it
        i = after


def make(space, recon, summary, brand, path=None):
    """Write the report and return its path. An existing report is never replaced."""
    logo = QImage(brand["logo"]) if brand["logo"] else None
    if logo is not None and logo.isNull():
        raise ValueError("The logo cannot be read as an image.")
    n = 1
    while path is None:
        candidate = space.folder / f"report-{n}.pdf"
        path, n = (None if candidate.exists() else candidate), n + 1
    out = QPdfWriter(str(path))
    out.setResolution(DPI)
    out.setTitle(f"Security test report: {line(space.scope.client)}")
    out.setCreator("Valcon Recon")
    out.setPageLayout(QPageLayout(QPageSize(QPageSize.PageSizeId.A4), QPageLayout.Orientation.Portrait, QMarginsF()))

    doc = QTextDocument()
    doc.documentLayout().setPaintDevice(out)
    font = plain_shapes(QFont("Inter"))
    font.setPointSizeF(10)
    doc.setDefaultFont(font)
    doc.setDocumentMargin(0)
    doc.setDefaultStyleSheet(
        f"body {{ color: {INK}; }} h1 {{ color: {brand['colour']}; font-size: 17pt; font-weight: 600; margin-top: 30px; margin-bottom: 8px; }}"
        "h2 { font-size: 12.5pt; font-weight: 600; margin-top: 22px; margin-bottom: 4px; }"
        "h3 { font-size: 10pt; font-weight: 600; margin-top: 8px; margin-bottom: 0px; } p, td { font-size: 10pt; } p { margin-top: 4px; margin-bottom: 8px; }")
    doc.setHtml(f"<body>{body(space, recon, summary, brand)}</body>")
    wide, high = WIDE - 2 * EDGE, HIGH - TOP - BOTTOM
    doc.setPageSize(QSizeF(wide, high))
    keep_together(doc, high)

    p = QPainter()
    if not p.begin(out):
        raise OSError(f"{path} cannot be written")
    try:
        cover(p, space, brand, logo)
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
