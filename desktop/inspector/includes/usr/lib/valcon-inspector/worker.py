"""One analysis step, run inside the sandbox that sandbox.py makes.

    worker.py STEP      the file to analyze is standard input, a sealed memory copy

Everything here handles hostile data, and the libraries it uses may have bugs that the
file exploits. So this process has no network, no access to the user's files, no way to
start programs and strict limits. What it prints is treated as untrusted by the caller,
which checks it and reads the evidence bytes again for itself.
"""
import bz2
import collections
import datetime
import gzip
import importlib
import io
import itertools
import json
import lzma
import math
import mmap
import os
import re
import resource
import struct
import sys
import tarfile
import zipfile
import zlib

MEMORY = 768 << 20      # address space, including the mapped file
CPU_SECONDS = 25
DECODED_ONE = 16 << 20  # most to unpack from one member or stream
DECODED_ALL = 96 << 20  # and from the whole file
MEMBERS = 2000
EVIDENCE = 8

data = None             # the file, mapped read-only
findings, facts, gaps = {}, [], {}
decoded = 0


# ── Reporting ────────────────────────────────────────────────────────────

def add(finding, evidence):
    f = findings.setdefault(finding, {"total": 0, "evidence": []})
    if evidence in f["evidence"]:
        return
    f["total"] += 1
    if len(f["evidence"]) < EVIDENCE:
        f["evidence"].append(evidence)


def at(offset, length, note=""):
    """Evidence that is in the file itself. The caller reads these bytes again."""
    if offset >= len(data):     # a false address, or the end of a file that is analyzed in part
        return inside("a place after the analyzed bytes", note or f"byte {offset:,}")
    return {"offset": offset, "length": min(length, 200), "note": note}


def inside(where, text):
    """Evidence from unpacked or interpreted content, which has no bytes to point at."""
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).replace(b"\0", b"").decode("latin-1")
    return {"where": str(where)[:200], "text": str(text)[:300]}


def fact(key, value):
    facts.append([key, str(value)[:600]])


def gap(code, count=1):
    gaps[code] = gaps.get(code, 0) + count


class Raw(io.RawIOBase):
    pos = 0

    def readable(self):
        return True

    seekable = readable

    def seek(self, offset, whence=0):
        self.pos = max(0, offset + (0, self.pos, len(data))[whence])
        return self.pos

    def readinto(self, buffer):
        chunk = data[self.pos:self.pos + len(buffer)]
        buffer[:len(chunk)] = chunk
        self.pos += len(chunk)
        return len(chunk)


def stream():
    """The file as a stream, for libraries that want one."""
    return io.BufferedReader(Raw())


# ── Shared helpers ───────────────────────────────────────────────────────

def entropy(chunk):
    if not chunk:
        return 0.0
    n = len(chunk)
    return -sum(c / n * math.log2(c / n) for c in collections.Counter(chunk).values())


def sample(start, length, most=4 << 20):
    return data[start:start + min(length, most)]


def inflate(chunk, wbits=15):
    """Unpack a zlib stream, bounded. Returns b"" if it is not one."""
    global decoded
    room = min(DECODED_ONE, DECODED_ALL - decoded)
    if room <= 0:
        return None
    try:
        out = zlib.decompressobj(wbits).decompress(chunk, room)
    except zlib.error:
        return b""
    decoded += len(out)
    return out


def patterns(where=None, content=None):
    """Run rules.yar over the file, or over content unpacked from the place `where`."""
    target = data if content is None else content
    seen = set()

    def warned(kind, _):
        gap("too-many-matches")
        return yara.CALLBACK_CONTINUE

    for match in rules.match(data=target, timeout=20, warnings_callback=warned):
        name = match.rule.replace("_", "-")
        for string in match.strings:
            for i in string.instances:
                if name == "address-by-number" and re.search(
                        rb"//(127\.|0\.0\.0\.0)", bytes(i.matched_data).replace(b"\0", b"")):
                    continue
                if (name, i.offset) in seen:
                    continue
                seen.add((name, i.offset))
                add(name, at(i.offset, i.matched_length) if content is None
                    else inside(where, i.matched_data))


# ── Steps ────────────────────────────────────────────────────────────────

def identify():
    fact("type", detector.from_buffer(data[:1 << 20]))
    fact("entropy", f"{entropy(sample(0, len(data), 16 << 20)):.2f}")


URL = re.compile(rb"https?://[^\s\"'<>()\\\x00-\x20\x7f-\xff]{4,200}", re.I)
URL_WIDE = re.compile(rb"h\0t\0t\0p\0(?:s\0)?:\0/\0/\0(?:[!-~]\0){4,200}", re.I)
BORING = re.compile(rb"https?://(schemas\.(openxmlformats|microsoft)\.|(www\.)?w3\.org/|ns\.adobe\.com/|"
                    rb"purl\.org/|(www\.)?aiim\.org/|purl\.oclc\.org/)", re.I)
BIDI = re.compile(rb"\xe2\x80[\xaa-\xae]|\xe2\x81[\xa6-\xa9]")


def content():
    patterns()
    seen = set()
    for rx in (URL, URL_WIDE):
        for m in rx.finditer(data):
            url = m[0].replace(b"\0", b"")
            if url in seen or BORING.match(url):
                continue
            if len(seen) >= 5000:
                break
            seen.add(url)
            add("web-addresses", at(m.start(), len(m[0])))
    if b"\0" not in data[:65536]:
        for m in BIDI.finditer(data):
            add("hidden-text-order", at(max(0, m.start() - 20), 60))


INJECTION = {b"VirtualAllocEx", b"WriteProcessMemory", b"CreateRemoteThread", b"NtUnmapViewOfSection",
             b"QueueUserAPC", b"SetThreadContext", b"NtCreateThreadEx", b"RtlCreateUserThread"}
KEYBOARD = {b"SetWindowsHookExA", b"SetWindowsHookExW", b"GetAsyncKeyState", b"GetKeyboardState"}


def pe():
    p = pefile.PE(data=data, fast_load=True)
    machine = pefile.MACHINE_TYPE.get(p.FILE_HEADER.Machine, hex(p.FILE_HEADER.Machine))
    fact("pe-kind", "library (DLL)" if p.is_dll() else "driver" if p.is_driver() else "program (EXE)")
    fact("pe-machine", str(machine).removeprefix("IMAGE_FILE_MACHINE_"))
    stamp = datetime.datetime.fromtimestamp(p.FILE_HEADER.TimeDateStamp, datetime.timezone.utc)
    fact("pe-time", f"{stamp:%Y-%m-%d %H:%M} UTC")
    names = []
    for s in p.sections[:96]:
        name = s.Name.rstrip(b"\0").decode("latin-1")
        runs, writes = bool(s.Characteristics & 0x20000000), bool(s.Characteristics & 0x80000000)
        e = entropy(sample(s.PointerToRawData, s.SizeOfRawData))
        names.append(f"{name} ({e:.1f})")
        header = s.get_file_offset()
        if runs and writes:
            add("pe-writable-code", at(header, 40, f"section {name}"))
        if (runs and s.SizeOfRawData > 4096 and e > 7.2) or name.startswith("UPX"):
            add("pe-packed", at(header, 40, f"section {name}, randomness {e:.1f} of 8"))
    fact("pe-sections", ", ".join(names) or "none")

    signature = p.OPTIONAL_HEADER.DATA_DIRECTORY[4] if len(p.OPTIONAL_HEADER.DATA_DIRECTORY) > 4 else None
    signed = signature is not None and signature.VirtualAddress and signature.Size
    if signed:
        add("pe-signature-present", at(signature.VirtualAddress, 32, f"{signature.Size} bytes"))
    end = p.get_overlay_data_start_offset()
    if end is not None and not (signed and signature.VirtualAddress - end < 16):
        add("pe-extra-data", at(end, 32, f"{len(data) - end} bytes, randomness "
                                         f"{entropy(sample(end, len(data) - end)):.1f} of 8"))

    try:
        p.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
    except pefile.PEFormatError:
        gap("pe-imports")
    libraries, found = [], collections.defaultdict(list)
    for entry in getattr(p, "DIRECTORY_ENTRY_IMPORT", []):
        libraries.append(entry.dll.decode("latin-1"))
        for i in entry.imports:
            if i.name in INJECTION:
                found["pe-injection"].append(i)
            if i.name in KEYBOARD:
                found["pe-input-capture"].append(i)
    if libraries:
        fact("pe-libraries", ", ".join(libraries))
    if len(found["pe-injection"]) < 2:      # one of them alone says little
        found.pop("pe-injection")
    for finding, imports in found.items():
        for i in imports:
            add(finding, at(i.name_offset, len(i.name)) if i.name_offset else inside("import table", i.name))


def elf():
    f = ELFFile(data)
    fact("elf-kind", {"ET_EXEC": "program", "ET_DYN": "program or shared library", "ET_REL": "object file or kernel module",
                      "ET_CORE": "memory dump"}.get(f.header.e_type, f.header.e_type))
    fact("elf-machine", f.get_machine_arch())
    for n in range(min(f.num_segments(), 256)):
        s = f.get_segment(n)
        header = f.header.e_phoff + n * f.header.e_phentsize
        runs, writes = s.header.p_flags & 1, s.header.p_flags & 2
        if s.header.p_type == "PT_LOAD" and runs:
            if writes:
                add("elf-writable-code", at(header, f.header.e_phentsize, f"segment {n}"))
            e = entropy(sample(s.header.p_offset, s.header.p_filesz))
            if s.header.p_filesz > 4096 and e > 7.2:
                add("elf-packed", at(header, f.header.e_phentsize, f"segment {n}, randomness {e:.1f} of 8"))
        if s.header.p_type == "PT_GNU_STACK" and runs:
            add("elf-executable-stack", at(header, f.header.e_phentsize, f"segment {n}"))
        if s.header.p_type == "PT_INTERP":
            loader = data[s.header.p_offset:s.header.p_offset + min(s.header.p_filesz, 200)].rstrip(b"\0")
            if not re.fullmatch(rb"/(usr/)?lib(32|64|x32)?/[\w./-]*ld[\w.-]*", loader) or b".." in loader:
                add("elf-loader", at(s.header.p_offset, len(loader)))
        if s.header.p_type == "PT_DYNAMIC":
            needed = [t.needed for t, _ in zip(s.iter_tags("DT_NEEDED"), range(200))]
            if needed:
                fact("elf-libraries", ", ".join(needed))


# Office

AUTO = re.compile(rb"\b(Auto_?(Open|Exec|Close|Exit|New)|Document_?(Open|Close|New|BeforeClose)|"
                  rb"Workbook_(Open|Activate|BeforeClose)|\w+_(Layout|Painted|GotFocus))\b", re.I)
REACH = re.compile(rb"\b(Shell(Execute\w*)?|WScript\.Shell|Shell\.Application|URLDownloadToFile\w?|"
                   rb"(MSXML2|Microsoft)\.\w*XMLHTTP|WinHttp\.WinHttpRequest|ADODB\.Stream|powershell|cmd\.exe|"
                   rb"winmgmts|Win32_Process|CreateThread|VirtualAlloc\w*|RtlMoveMemory|MacScript)\b", re.I)


def vba_text(stream):
    """Unpack VBA source (MS-OVBA 2.4.1). Returns b"" if it is damaged."""
    out, pos = bytearray(), 1
    if not stream or stream[0] != 1:
        return b""
    while pos + 2 <= len(stream) and len(out) < DECODED_ONE:
        header = struct.unpack_from("<H", stream, pos)[0]
        if (header >> 12) & 7 != 3:
            break
        end = min(len(stream), pos + (header & 0xFFF) + 3)
        pos += 2
        start = len(out)
        if not header & 0x8000:
            out += stream[pos:pos + 4096]
            pos = end
            continue
        while pos < end:
            flags = stream[pos]
            pos += 1
            for bit in range(8):
                if pos >= end:
                    break
                if not flags >> bit & 1:
                    out.append(stream[pos])
                    pos += 1
                    continue
                if pos + 2 > end:
                    return bytes(out)
                token = struct.unpack_from("<H", stream, pos)[0]
                pos += 2
                done = len(out) - start
                bits = max(4, (done - 1).bit_length()) if done else 4
                offset = (token >> (16 - bits)) + 1
                if offset > done:
                    return bytes(out)
                for _ in range((token & (0xFFFF >> bits)) + 3):
                    out.append(out[-offset])
    return bytes(out)


def macro(where, source):
    first = next((l for l in source.splitlines() if l.strip() and not l.startswith(b"Attribute")), None)
    if first is None:       # every document module has an empty stub
        return
    add("office-macro", inside(where, first))
    autos = {m[0].lower(): m for m in AUTO.finditer(source)}
    reach = {m[0].lower(): m for m in REACH.finditer(source)}

    def line(m):
        start = source.rfind(b"\n", 0, m.start()) + 1
        return source[start:start + 300].split(b"\n")[0].strip()

    for m in autos.values():
        add("office-auto-macro", inside(where, line(m)))
    for m in reach.values():
        add("office-macro-commands", inside(where, line(m)))
    patterns(where, source)


def ole_streams(raw, prefix=""):
    global decoded
    o = olefile.OleFileIO(io.BytesIO(raw))
    names = o.listdir()[:MEMBERS]
    if not prefix:
        fact("office-streams", ", ".join("/".join(n) for n in names))
        if o.root.clsid.upper().startswith("000C10"):
            gap("msi")
    for n in names:
        where = prefix + "/".join(n)
        last = n[-1].lower()
        if last in ("encryptedpackage", "encryptioninfo"):
            if last == "encryptedpackage":
                gap("office-encrypted")
            continue
        size = o.get_size(n)
        if size > DECODED_ONE or decoded + size > DECODED_ALL:
            gap("archive-skipped")
            continue
        body = o.openstream(n).read()
        decoded += len(body)
        if last == "\x01ole10native":
            add("office-embedded-object", inside(where, body[6:200]))
        if last == "worddocument" and len(body) > 12 and body[11] & 1:
            gap("office-encrypted")
        if re.search(rb"\x13\s{0,5}DDE(AUTO)?\s", body.replace(b"\0", b""), re.I):
            m = re.search(rb"DDE(AUTO)?\s[ -~]{0,200}", body.replace(b"\0", b""), re.I)
            add("office-dde", inside(where, m[0]))
        for m in re.finditer(rb"\x00Attribut[^e]", body):
            text = vba_text(body[m.start() - 3:]) if m.start() >= 3 else b""
            if text:
                macro(where, text)
            else:
                gap("office-macro-unreadable")
    if "office-auto-macro" in findings and "office-macro-commands" in findings:
        for part, most in (("office-auto-macro", 2), ("office-macro-commands", 4)):
            for evidence in findings[part]["evidence"][:most]:
                add("office-auto-commands", evidence)


def ole():
    ole_streams(data[:])


def rtf():
    for m in re.finditer(rb"\\objdata|\\objocx|\\objupdate|\\objautlink", data):
        add("office-embedded-object", at(m.start(), 120))
    for m in re.finditer(rb"\\\*\\template\s{0,5}\{?\s{0,5}(https?:|\\\\\\\\|file:)", data, re.I):
        add("office-remote-content", at(m.start(), 160))
    for m in re.finditer(rb"\bDDE(AUTO)?\s{1,5}[^\r\n]{0,150}", data):
        add("office-dde", at(m.start(), len(m[0])))
    # Objects are stored as hexadecimal text.
    for m in re.finditer(rb"(?:[0-9a-fA-F]{2}\s{0,4}){512,}", data):
        try:
            raw = bytes.fromhex(m[0][:2 * DECODED_ONE].decode())
        except ValueError:
            continue
        patterns(f"object data at byte {m.start()}", raw)


def ooxml(z, members):
    """Office checks on the parts of a .docx, .xlsx or .pptx."""
    for m, body in members:
        low = m.filename.lower()
        if low.endswith("vbaproject.bin") or body[:4] == b"\xd0\xcf\x11\xe0":
            if low.endswith("vbaproject.bin"):
                try:
                    ole_streams(body, m.filename + ": ")
                except Exception:
                    gap("office-macro-unreadable")
        if "/embeddings/" in low or "/activex/" in low and low.endswith(".bin"):
            add("office-embedded-object", at(m.header_offset, 30 + len(m.filename)))
        if "/macrosheets/" in low and low.endswith((".xml", ".bin")):
            add("office-old-macros", at(m.header_offset, 30 + len(m.filename)))
        if low.endswith(".rels"):
            for r in re.finditer(rb"<Relationship\b[^>]{0,4000}>", body):
                if re.search(rb"TargetMode\s*=\s*[\"']External", r[0], re.I) and re.search(
                        rb"/(attachedTemplate|oleObject|frame|externalLinkPath|subDocument)[\"']", r[0], re.I):
                    add("office-remote-content", inside(m.filename, r[0]))
        if low.startswith("word/") and low.endswith(".xml"):
            text = b"".join(re.findall(rb"<w:instrText[^>]{0,200}>([^<]{0,2000})", body))
            text += b"".join(re.findall(rb"w:instr=[\"']([^\"']{0,2000})", body))
            d = re.search(rb"\bDDE(AUTO)?\b.{0,200}", text, re.I | re.S)
            if d:
                add("office-dde", inside(m.filename, d[0]))


# PDF

def pdf_name(word):
    """A pattern for /Word that also accepts characters written as #xx."""
    return b"/" + b"".join(b"(?:%c|#%02x|#%02X)" % (c, c, c) for c in word.encode()) + rb"(?=[\s/<>\[\]()%]|$)"


PDF_NAMES = {"JavaScript": "pdf-javascript", "JS": "pdf-javascript", "Launch": "pdf-launch",
             "OpenAction": "pdf-auto-action", "AA": "pdf-auto-action", "EmbeddedFile": "pdf-embedded-file",
             "Encrypt": None}


def pdf():
    names = [(re.compile(pdf_name(w)), f) for w, f in PDF_NAMES.items()]

    def search(target, where=None):
        for rx, finding in names:
            for m in rx.finditer(target):
                if finding is None:
                    if where is None:
                        gaps["pdf-encrypted"] = 1
                    continue
                excerpt = target[m.start():m.start() + 120]
                add(finding, at(m.start(), 120) if where is None else inside(where, excerpt))
                if b"#" in m[0]:
                    add("pdf-hidden-names", at(m.start(), len(m[0])) if where is None else inside(where, m[0]))

    search(data)
    total = skipped = 0
    for m in re.finditer(rb"stream\r?\n", data):
        if data[max(0, m.start() - 3):m.start()] == b"end":
            continue
        total += 1
        if total > MEMBERS:
            skipped += 1
            continue
        head = data[max(0, m.start() - 600):m.start()]
        head = head[head.rfind(b" obj"):] if b" obj" in head else head
        if b"/Filter" not in head and b"/F" not in head:
            continue                    # stored as is, already searched
        if re.search(rb"/(DCT|JPX|JBIG2|CCITTFax)Decode", head):
            skipped += 1
            continue
        body = inflate(data[m.end():m.end() + DECODED_ONE])
        if not body:
            skipped += 1
            continue
        where = f"data stream at byte {m.end()}"
        search(body, where)
        patterns(where, body)
    fact("pdf-streams", total)
    if skipped:
        gap("pdf-streams", skipped)


# Archives

PROGRAM = re.compile(r"\.(exe|scr|com|pif|dll|cpl|msi|bat|cmd|ps1|vbs|vbe|js|jse|wsf|hta|lnk|jar|sh|desktop|"
                     r"apk|appimage|run|deb|rpm|iso|img|vhdx?|reg|chm)$", re.I)
DOCUMENT = r"(pdf|docx?|xlsx?|pptx?|odt|rtf|txt|csv|jpe?g|png|gif|mp[34]|html?|zip)"
DISGUISED = re.compile(rf"\.{DOCUMENT}[\s._]*\.(exe|scr|com|pif|bat|cmd|ps1|vbs|vbe|js|jse|wsf|hta|lnk|sh|desktop)$", re.I)
BIDI_TEXT = re.compile("[\u202a-\u202e\u2066-\u2069]")
NESTED = (b"PK\3\4", b"7z\xbc\xaf\x27\x1c", b"Rar!", b"\xd0\xcf\x11\xe0", b"%PDF", b"\x1f\x8b\x08", b"\xfd7zXZ")


def member(name, evidence, office=False):
    """Checks on a name in an archive."""
    parts = re.split(r"[/\\]", name)
    if ".." in parts or name.startswith(("/", "\\")) or re.match(r"[A-Za-z]:[/\\]", name):
        add("archive-escape", evidence)
    if DISGUISED.search(name) or BIDI_TEXT.search(name):
        add("archive-disguised", evidence)
    elif PROGRAM.search(name) and not office:
        add("archive-program", evidence)


def member_content(name, body, office=False):
    if body[:2] == b"MZ" and b"PE\0\0" in body[:4096] or body[:4] == b"\x7fELF":
        if not PROGRAM.search(name):
            add("archive-program", inside(name, body[:32]))
    if body.startswith(NESTED) and not (office and name.lower().endswith(".bin")):
        gap("archive-nested")
    patterns(name, body)


def zip_archive():
    global decoded
    z = zipfile.ZipFile(stream())
    members = z.infolist()
    names = {m.filename for m in members[:MEMBERS]}
    office = "[Content_Types].xml" in names or "mimetype" in names
    total = sum(m.file_size for m in members)
    packed = sum(m.compress_size for m in members)
    fact("archive-members", len(members))
    fact("archive-size", f"{total:,} bytes")
    if total > 1 << 30 and total > 100 * max(packed, 1):
        add("archive-bomb", inside("archive index", f"{packed:,} bytes unpack to {total:,} bytes"))
    if len(members) > MEMBERS:
        gap("archive-skipped", len(members) - MEMBERS)
    read = []
    for m in members[:MEMBERS]:
        where = at(m.header_offset, 30 + len(m.filename.encode("utf-8", "replace")))
        member(m.filename, where, office)
        if m.is_dir():
            continue
        if m.flag_bits & 1:
            add("archive-encrypted", where)
            gap("archive-encrypted")
            continue
        if m.file_size > DECODED_ONE or decoded + m.file_size > DECODED_ALL:
            gap("archive-skipped")
            continue
        try:
            with z.open(m) as f:
                body = f.read(DECODED_ONE)
        except (zipfile.BadZipFile, RuntimeError, zlib.error, lzma.LZMAError, struct.error, EOFError, OSError, ValueError):
            gap("archive-skipped")
            continue
        decoded += len(body)
        member_content(m.filename, body, office)
        if office:
            read.append((m, body))
    if office:
        ooxml(z, read)


def tar_archive():
    global decoded
    count = 0
    with tarfile.open(fileobj=stream(), mode="r|*") as t:
        for m in itertools.islice(t, MEMBERS + 1):
            count += 1
            if count > MEMBERS:
                gap("archive-skipped")
                break
            evidence = inside("archive index", m.name + (f" -> {m.linkname}" if m.linkname else ""))
            member(m.name, evidence)
            if m.issym() or m.islnk():
                if m.linkname.startswith("/") or ".." in m.linkname.split("/"):
                    add("archive-escape", evidence)
            if not m.isreg():
                continue
            if m.size > DECODED_ONE or decoded + m.size > DECODED_ALL:
                gap("archive-skipped")
                continue
            body = t.extractfile(m).read(DECODED_ONE)
            decoded += len(body)
            member_content(m.name, body)
    fact("archive-members", count)


def compressed(opener):
    """A single compressed file, such as .gz. A compressed tar goes to tar_archive."""
    raw = opener(stream())
    head = raw.read(512)
    if head[257:262] == b"ustar":
        return tar_archive()
    body = head + raw.read(DECODED_ONE - 512)
    if raw.read(1):
        gap("archive-skipped")
    fact("archive-members", 1)
    member_content("compressed contents", body)


def archive():
    if data[257:262] == b"ustar":
        tar_archive()
    elif data[:3] == b"\x1f\x8b\x08":
        compressed(lambda f: gzip.GzipFile(fileobj=f))
    elif data[:3] == b"BZh":
        compressed(bz2.BZ2File)
    elif data[:6] == b"\xfd7zXZ\0":
        compressed(lzma.LZMAFile)
    elif data[:4] in (b"Rar!", b"7z\xbc\xaf") or b"PK\5\6" not in data[-70000:]:
        gap("archive-format")
    else:
        zip_archive()


# Launchers

def launcher():
    if data[:4] != b"L\0\0\0":
        for m in re.finditer(rb"^(Exec|URL)\s*=[^\r\n]{0,300}", data, re.M):
            add("launcher-command", at(m.start(), len(m[0])))
        return
    # Windows shortcut (MS-SHLLINK): a header, two optional blocks, then counted strings.
    flags, pos = struct.unpack_from("<I", data, 20)[0], 76
    if flags & 1:
        pos += 2 + struct.unpack_from("<H", data, pos)[0]
    if flags & 2:
        pos += struct.unpack_from("<I", data, pos)[0]
    wide = 2 if flags & 0x80 else 1
    for bit, label in ((4, "description"), (8, "program"), (16, "folder"), (32, "arguments"), (64, "icon")):
        if not flags & bit:
            continue
        length = struct.unpack_from("<H", data, pos)[0] * wide
        if label in ("program", "arguments"):
            add("launcher-command", at(pos + 2, length, label))
        pos += 2 + length
    if not flags & (8 | 32):
        add("launcher-command", at(0, 76, "the target is stored in a form that is not decoded"))


STEPS = {"identify": identify, "content": content, "pe": pe, "elf": elf, "ole": ole, "rtf": rtf,
         "pdf": pdf, "archive": archive, "launcher": launcher}


# ── Confinement ──────────────────────────────────────────────────────────

def limit(what, value):
    resource.setrlimit(what, (value, value))


def confine():
    """Allow only the system calls that reading memory and printing a result need."""
    import errno
    import seccomp
    from seccomp import Arg, EQ, MASKED_EQ
    f = seccomp.SyscallFilter(seccomp.ERRNO(errno.EPERM))
    for name in ("read", "pread64", "close", "fstat", "newfstatat", "lseek", "munmap", "mremap", "brk",
                 "madvise", "futex", "rt_sigaction", "rt_sigprocmask", "rt_sigreturn", "sigaltstack",
                 "clock_gettime", "gettimeofday", "getrandom", "getpid", "gettid", "exit", "exit_group",
                 "getdents64", "restart_syscall", "sched_yield"):
        f.add_rule(seccomp.ALLOW, name)
    f.add_rule(seccomp.ALLOW, "write", Arg(0, EQ, 1))
    f.add_rule(seccomp.ALLOW, "write", Arg(0, EQ, 2))
    # Python loads some modules late. Opening for reading only, no new file.
    f.add_rule(seccomp.ALLOW, "openat", Arg(2, MASKED_EQ, 0o3 | 0o100 | 0o1000, 0))
    f.add_rule(seccomp.ALLOW, "fcntl", Arg(1, EQ, 1))       # F_GETFD
    f.add_rule(seccomp.ALLOW, "mmap", Arg(2, MASKED_EQ, mmap.PROT_EXEC, 0))
    f.add_rule(seccomp.ALLOW, "mprotect", Arg(2, MASKED_EQ, mmap.PROT_EXEC, 0))
    f.load()


# Loaded before confine(), which also blocks loading native libraries.
LIBRARIES = {"identify": ("magic",), "content": ("yara",), "pe": ("pefile",), "ole": ("yara", "olefile"),
             "rtf": ("yara",), "pdf": ("yara",), "archive": ("yara", "olefile")}


def prepare(step):
    if step.startswith("probe-"):
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        globals()["probes"] = importlib.import_module("probes")
    for name in LIBRARIES.get(step, ()):
        globals()[name] = importlib.import_module(name)
    if step == "elf":
        globals()["ELFFile"] = importlib.import_module("elftools.elf.elffile").ELFFile
    if step == "identify":
        globals()["detector"] = magic.Magic()
    if "yara" in globals():
        here = os.path.dirname(os.path.abspath(__file__))
        globals()["rules"] = yara.compile(os.path.join(here, "rules.yar"))


def probe(step):
    """Steps for valcon-inspect --self-test. Returns what to print."""
    if step == "probe-memory":
        try:
            bytearray(MEMORY)
        except MemoryError:
            return {"problem": "memory"}
    if step == "probe-time":
        while True:
            pass
    if step == "probe-output":
        while True:
            sys.stdout.write("x" * 65536)
    if step == "probe-crash":
        import ctypes
        ctypes.string_at(1)
    if step == "probe-lie":
        return {"problem": None, "findings": [{"id": "perfectly-safe", "total": 1, "evidence": [{"where": "", "text": ""}]}]}
    if step in ("probe-sandbox", "probe-filter", "probe-malware"):
        probes.target(sys.argv[2])
        return {"problem": None, "escaped": probes.run(step != "probe-sandbox")}
    return {}


def main():
    global data
    step = sys.argv[1]
    if step == "probe-malware":     # its caller sets the limits and the filter
        prepare(step)
        json.dump(probe(step), sys.stdout)
        return
    limit(resource.RLIMIT_AS, MEMORY)
    limit(resource.RLIMIT_CPU, CPU_SECONDS)
    limit(resource.RLIMIT_CORE, 0)
    limit(resource.RLIMIT_FSIZE, 0)
    limit(resource.RLIMIT_NOFILE, 64)
    size = os.fstat(0).st_size
    data = mmap.mmap(0, size, access=mmap.ACCESS_READ)
    prepare(step)
    if step != "probe-sandbox":
        confine()
    if step.startswith("probe-"):
        json.dump(probe(step), sys.stdout)
        return
    problem = None
    try:
        STEPS[step]()
    except MemoryError:
        problem = "memory"
    except Exception as e:
        # The findings made before the failure are still reported.
        problem = "time" if type(e).__name__ == "TimeoutError" else "error"
        print(f"{type(e).__name__}: {e}", file=sys.stderr)
    out = json.dumps({"problem": problem, "facts": facts, "gaps": gaps,
                      "findings": [{"id": k, **v} for k, v in findings.items()]})
    sys.stdout.write(out)
    sys.stdout.flush()


if __name__ == "__main__":
    main()
