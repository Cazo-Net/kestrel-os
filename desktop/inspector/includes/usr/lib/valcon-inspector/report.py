"""Turn a report into text or a self-contained HTML page. JSON is the report itself."""
import html

import catalogue


def size_text(n):
    value = float(n)
    for unit in ("bytes", "KB", "MB", "GB", "TB"):
        if value < 1000 or unit == "TB":
            break
        value /= 1000
    return f"{n:,} bytes" if unit == "bytes" else f"{value:.1f} {unit} ({n:,} bytes)"


def file_rows(report):
    f = report["file"]
    rows = [("Name", f["name"]), ("Location", f["path"])]
    if "link_to" in f:
        rows.append(("Link to", f["link_to"]))
    rows += [("Size", size_text(f["size"])), ("Last changed", f["modified"].replace("T", " ").replace("+00:00", " UTC")),
             ("Marked as a program", "Yes" if f["marked_executable"] else "No")]
    if f.get("changed_while_reading"):
        rows.append(("Note", "The file changed while it was being copied. This report is about the copy."))
    rows += [(x["label"], x["value"]) for x in report["facts"]]
    return rows + [("SHA-256", f["sha256"]), ("SHA-1", f["sha1"]), ("MD5", f["md5"])]


def evidence_text(e):
    """(where, what) for one piece of evidence."""
    if e["kind"] == "name":
        return "Name or type", e["text"]
    if e["kind"] == "signature":
        return "ClamAV signature", e["text"]
    if e["kind"] == "decoded":
        return f"Unpacked from {e['where']}", e["text"]
    where = f"Byte {e['offset']:,}" + (f", {e['note']}" if e["note"] else "")
    readable = sum(c != "·" for c in e["text"]) > 0.7 * len(e["text"])
    return where, e["text"] if readable else f"{e['hex']}   {e['text'][:32]}"


def more(f):
    n = f["evidence_total"] - len(f["evidence"])
    return f"and {n:,} more" if n > 0 else ""


def as_text(report):
    out = [f"Valcon Inspector report: {report['file']['name']}", "", report["summary"]["text"], ""]
    out.append("FINDINGS")
    if not report["findings"]:
        out.append("  None")
    for f in report["findings"]:
        out += [f"  [{catalogue.LEVEL_NAMES[f['level']]}] {f['title']}", f"    {f['meaning']}"]
        for e in f["evidence"]:
            where, what = evidence_text(e)
            out.append(f"      {where}: {what}")
        if more(f):
            out.append(f"      {more(f)}")
    out += ["", "FILE"] + [f"  {k}: {v}" for k, v in file_rows(report)]
    out += ["", "CHECKS"] + [f"  {c['title']}: {'finished' if c['status'] == 'done' else 'did not finish. ' + c['detail']}"
                            for c in report["checks"]]
    out += ["", "NOT CHECKED"] + [f"  - {n}" for n in report["not_checked"]]
    out += ["", f"Valcon Inspector {report['inspector']}, {report['created']}. The file was not opened, run, "
                "changed or sent anywhere."]
    return "\n".join(out)


STYLE = """
body{font:15px/1.5 "Hanken Valcon",Inter,system-ui,sans-serif;color:#1f1c18;max-width:52rem;margin:2rem auto;padding:0 1rem}
h1{font-size:1.5rem;overflow-wrap:anywhere}h2{font-size:1.1rem;margin-top:2rem}
.sum{border-left:5px solid #857a6c;background:#f6f2ec;padding:.8rem 1rem;font-weight:600}
.high{border-color:#c62f2f}.medium{border-color:#c47a12}.note{border-color:#857a6c}
.f{border:1px solid #ddd5c9;border-left-width:5px;padding:.6rem 1rem;margin:.8rem 0;break-inside:avoid}
.f h3{margin:.1rem 0;font-size:1rem}.l{font-size:.8rem;color:#5e554a}
code{font:13px/1.5 'JetBrains Mono',monospace;overflow-wrap:anywhere;white-space:pre-wrap}
table{border-collapse:collapse;width:100%}td,th{text-align:left;vertical-align:top;padding:.3rem .8rem .3rem 0;
border-bottom:1px solid #e9e3d9;overflow-wrap:anywhere}th{width:13rem;font-weight:500;color:#5e554a}
"""


def as_html(report):
    e = html.escape
    out = ["<!DOCTYPE html><html lang=en><meta charset=utf-8>",
           "<meta http-equiv=Content-Security-Policy content=\"default-src 'none'; style-src 'unsafe-inline'\">",
           f"<title>Valcon Inspector report</title><style>{STYLE}</style>",
           f"<h1>{e(report['file']['name'])}</h1>",
           f"<p class='sum {report['summary']['level']}'>{e(report['summary']['text'])}</p><h2>Findings</h2>"]
    if not report["findings"]:
        out.append("<p>None</p>")
    for f in report["findings"]:
        out.append(f"<div class='f {f['level']}'><span class=l>{catalogue.LEVEL_NAMES[f['level']]}</span>"
                   f"<h3>{e(f['title'])}</h3><p>{e(f['meaning'])}</p>")
        for x in f["evidence"]:
            where, what = evidence_text(x)
            out.append(f"<p><span class=l>{e(where)}</span><br><code>{e(what)}</code></p>")
        out.append(f"<p class=l>{e(more(f))}</p></div>" if more(f) else "</div>")
    out.append("<h2>File</h2><table>" + "".join(f"<tr><th>{e(k)}<td>{e(v)}" for k, v in file_rows(report)) + "</table>")
    out.append("<h2>Checks</h2><table>" + "".join(
        f"<tr><th>{e(c['title'])}<td>{'Finished' if c['status'] == 'done' else 'Did not finish. ' + e(c['detail'])}"
        for c in report["checks"]) + "</table>")
    out.append("<h2>Not checked</h2><ul>" + "".join(f"<li>{e(n)}" for n in report["not_checked"]) + "</ul>")
    out.append(f"<p class=l>Valcon Inspector {e(report['inspector'])}, {e(report['created'])}. The file was not opened, "
               "run, changed or sent anywhere. Evidence is quoted from the file and may be written to mislead.</p></html>")
    return "\n".join(out)
