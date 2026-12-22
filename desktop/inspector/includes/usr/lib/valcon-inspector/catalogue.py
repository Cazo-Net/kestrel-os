"""Everything the Inspector can say about a file, in Valcon's own words.

The isolated analysis refers to findings, facts and gaps by the ids below and supplies
evidence. It cannot add wording of its own, so text from a hostile file never appears as
if Valcon had written it.
"""

HIGH, MEDIUM, NOTE = "high", "medium", "note"
LEVELS = (HIGH, MEDIUM, NOTE)
LEVEL_NAMES = {HIGH: "Strong warning sign", MEDIUM: "Worth a closer look", NOTE: "Good to know"}

# id: (level, title, what it means)
FINDINGS = {
    # The name and the type
    "name-hidden-order": (HIGH, "The file name hides its real ending",
        "The name contains invisible characters that change the order in which it is displayed. "
        "This is used to make a program look like a document."),
    "name-double-ending": (HIGH, "A program is named like a document",
        "The name has a document or media ending followed by a program ending, so it can look harmless "
        "where the last part is hidden or overlooked."),
    "name-padding": (MEDIUM, "The file name pushes its ending out of view",
        "A long run of spaces comes before the ending, so a file list may not show what kind of file this is."),
    "disguised-program": (HIGH, "The contents are a program, but the name says otherwise",
        "The first bytes identify something that can run, while the name ends like a document, picture or text file."),
    "type-mismatch": (MEDIUM, "The contents do not match the file name",
        "The first bytes are not what a file with this ending normally starts with."),
    "several-formats": (NOTE, "The file can be read as more than one format",
        "Different programs may see different contents. Self-extracting archives do this normally; "
        "it is also a way to get past filters."),
    # Patterns, see rules.yar
    "eicar-test-file": (HIGH, "This contains the EICAR antivirus test text",
        "EICAR is a harmless, standard text for testing security tools. It is not malware, but it is meant "
        "to be reported as if it were."),
    "known-malware": (HIGH, "This matches known malware",
        "ClamAV's database has a signature for something in this file. Signatures are sometimes wrong, but treat "
        "the file as dangerous unless you can show otherwise."),
    "suspected-malware": (MEDIUM, "ClamAV considers this suspicious",
        "It matches a general rule, not a particular piece of known malware."),
    "encoded-powershell": (HIGH, "Runs a hidden PowerShell command",
        "PowerShell is started with an encoded command, which hides what it does from a reader."),
    "download-and-run": (HIGH, "Contains a command that downloads and runs code",
        "The text matches a command that fetches something from a network and runs it straight away."),
    "decode-and-run": (HIGH, "Contains code that decodes and runs hidden code",
        "The text matches a command that unpacks encoded text and runs the result, which hides what it does."),
    "reverse-shell": (HIGH, "Contains a remote control command",
        "The text matches a known way to give another computer a command line on this one."),
    "encoded-program": (HIGH, "Contains a Windows program hidden as text",
        "The beginning of a Windows program is present in an encoded form."),
    "removes-backups": (HIGH, "Contains a command that removes backups",
        "The text matches commands that delete Windows recovery copies. Ransomware commonly does this."),
    "weakens-security": (MEDIUM, "Contains a command that turns off protection",
        "The text matches a command that disables a security feature."),
    "steals-passwords": (MEDIUM, "Mentions password extraction",
        "The text matches names used by tools that read passwords from memory. Security testing tools contain them too."),
    "starts-itself": (MEDIUM, "Refers to a way of starting automatically",
        "The text names a place that programs use to start again after a restart. Many installers do this for "
        "ordinary reasons."),
    "hidden-window": (MEDIUM, "Starts a command with a hidden window",
        "The text matches an option that keeps a command out of sight."),
    "embedded-program": (MEDIUM, "Contains a Windows program",
        "Text found at the beginning of Windows programs is present inside a file of another type."),
    "address-by-number": (MEDIUM, "Contains a web address that uses a number instead of a name",
        "Ordinary services normally use names. Addresses on private networks also look like this."),
    "web-addresses": (NOTE, "Contains web addresses",
        "None of them was contacted. Common document format addresses are left out."),
    "hidden-text-order": (NOTE, "The script contains characters that change text order",
        "What a reader sees may not be what runs. These characters are normal in Arabic and Hebrew text."),
    # Windows programs
    "pe-writable-code": (MEDIUM, "Part of the program can both change and run",
        "A section is marked writable and executable. Ordinary compilers avoid this; packers and "
        "self-modifying code need it."),
    "pe-packed": (MEDIUM, "The program code looks compressed or encrypted",
        "The code is hard to analyze because it is packed. Some ordinary programs are packed too."),
    "pe-injection": (MEDIUM, "The program can place code in other programs",
        "It imports the set of Windows functions used to write into another program and start code there. "
        "Debuggers and security tools need them too."),
    "pe-input-capture": (MEDIUM, "The program can watch the keyboard",
        "It imports Windows functions that can record key presses. Hotkey and accessibility tools use them too."),
    "pe-extra-data": (NOTE, "There is extra data after the program",
        "Installers store their contents this way. It can also carry hidden data."),
    "pe-signature-present": (NOTE, "The program carries a digital signature, which was not verified",
        "A signature proves something only after it has been verified. Do not rely on it being there."),
    # Linux programs
    "elf-writable-code": (MEDIUM, "Part of the program can both change and run",
        "A memory segment is marked writable and executable, which ordinary compilers avoid."),
    "elf-packed": (MEDIUM, "The program code looks compressed or encrypted",
        "The code is hard to analyze because it is packed. Some ordinary programs are packed too."),
    "elf-executable-stack": (NOTE, "The program asks for an executable stack",
        "This switches off a common protection. Old or hand-written code sometimes needs it."),
    "elf-loader": (MEDIUM, "The program uses an unusual loader",
        "It asks for a loader outside the system folders, so other code would run first."),
    # Office documents
    "office-macro": (MEDIUM, "The document contains macros",
        "Macros are small programs. Do not enable them unless you trust the sender and expected them."),
    "office-auto-macro": (MEDIUM, "A macro is set to run by itself",
        "A macro has a name that Office starts automatically, for example when the document opens."),
    "office-macro-commands": (MEDIUM, "A macro uses functions that reach outside the document",
        "The macro text names functions that can start programs, download files or control Windows."),
    "office-auto-commands": (HIGH, "A macro runs by itself and reaches outside the document",
        "The document combines an automatic macro with functions that can start programs or download files. "
        "This is the usual pattern of a malicious document."),
    "office-remote-content": (HIGH, "The document loads a template or object from elsewhere",
        "Opening it could fetch content from another computer, which can carry macros or reveal who opened it."),
    "office-embedded-object": (MEDIUM, "The document contains an embedded object",
        "An embedded object can be another file or a program that opens when clicked."),
    "office-old-macros": (HIGH, "The document contains Excel 4 macro sheets",
        "This old kind of macro is rare in current documents and common in malicious ones."),
    "office-dde": (HIGH, "The document contains a field that can start a program",
        "A DDE field can make Office run a command when the document is opened."),
    # PDF
    "pdf-javascript": (MEDIUM, "The PDF contains JavaScript",
        "Some forms need it, but most documents do not. It has been used to attack PDF readers."),
    "pdf-launch": (HIGH, "The PDF can ask to start a program",
        "It contains a launch action, which ordinary documents do not need."),
    "pdf-auto-action": (NOTE, "The PDF does something when it opens",
        "Often this only sets the first page or zoom. Together with JavaScript it deserves attention."),
    "pdf-embedded-file": (MEDIUM, "The PDF contains another file",
        "Attached files can be programs or documents of their own."),
    "pdf-hidden-names": (MEDIUM, "The PDF disguises its own commands",
        "Command names are written with character codes. Normal software has no reason to do this."),
    # Archives
    "archive-program": (MEDIUM, "The archive contains a program or script",
        "This is normal for software, and unusual for something sent as a document or invoice."),
    "archive-disguised": (HIGH, "The archive contains a program named like a document",
        "A name inside combines a document ending with a program ending, or hides its real ending."),
    "archive-escape": (HIGH, "The archive tries to write outside its folder",
        "A name inside points to another folder. A careless unpacker would put or replace files there."),
    "archive-bomb": (HIGH, "The archive unpacks to an extreme size",
        "It claims to grow so much that unpacking could fill the disk."),
    "archive-encrypted": (MEDIUM, "The archive is protected with a password",
        "Its contents could not be read. Sending the password along with the file is a common way to get "
        "past mail filters."),
    # Launchers
    "launcher-command": (MEDIUM, "Opening this file runs a command",
        "It is a desktop launcher or shortcut. Its name and icon can be anything, so check the command."),
}

FACTS = {
    "type": "Type, from the contents",
    "malware-database": "Malware database",
    "entropy": "Randomness of the data, 0 to 8",
    "pe-kind": "Windows program type",
    "pe-machine": "Built for",
    "pe-time": "Build time, as claimed by the file",
    "pe-sections": "Sections",
    "pe-libraries": "Windows libraries used",
    "elf-kind": "Linux program type",
    "elf-machine": "Built for",
    "elf-libraries": "Libraries used",
    "office-streams": "Parts in the document",
    "pdf-streams": "Data streams in the PDF",
    "archive-members": "Files inside",
    "archive-size": "Unpacked size, as claimed",
}

CHECKS = {
    "name": "File name",
    "identify": "File type",
    "content": "Known patterns and web addresses",
    "pe": "Windows program structure",
    "elf": "Linux program structure",
    "ole": "Office document and macros",
    "rtf": "RTF document objects",
    "pdf": "PDF structure",
    "archive": "Archive contents",
    "launcher": "Launcher or shortcut command",
    "malware": "Known malware",
}

# Gaps that a check reports. %s takes one number.
GAPS = {
    "truncated": "Everything after the first %s bytes. The file is larger than the Inspector analyzes.",
    "too-many-matches": "Pattern matching stopped early because there were too many matches.",
    "archive-encrypted": "%s password-protected files in the archive.",
    "archive-skipped": "%s files in the archive that were too large, too many or damaged.",
    "archive-nested": "The contents of %s archives or documents inside this one.",
    "archive-format": "The contents of this archive. Its format is recognized but not opened.",
    "office-encrypted": "The contents of this document, because it is encrypted.",
    "office-macro-unreadable": "%s macro parts that could not be decoded.",
    "msi": "The actions in this Windows installer package.",
    "pdf-encrypted": "Text and scripts in this PDF, because it is encrypted.",
    "pdf-streams": "%s data streams in the PDF that were too large, too many or in an encoding that is not decoded.",
    "malware-limits": "Known malware in parts of the file that were too large or too deeply nested to scan.",
    "malware-encrypted": "Known malware inside password-protected parts.",
    "pe-imports": "The Windows functions this program uses, because its import table could not be read.",
}

# Said in every report.
NEVER_CHECKED = (
    "What the file does when it is opened or run. The Inspector never runs it.",
    "Whether others have reported this file. Nothing was looked up or sent over the network.",
    "Whether a digital signature is valid.",
)
NO_DATABASE = "Known malware. The malware database has not been downloaded to this computer."
AFTER_DATABASE = "Malware that is not in the database, which is from %s."
OLD_DATABASE = "Malware that is not in the database, which is from %s. Update it to recognize newer malware."
NEVER_CHECKED_FOR = {
    "pe": ("What the program's code does. It was not disassembled.",),
    "elf": ("What the program's code does. It was not disassembled.",),
    "ole": ("Compiled macro code, which can differ from the macro text.",),
    "pdf": ("Pictures and fonts, which can carry attacks on the PDF reader.",),
}

SUMMARY = {
    HIGH: "Strong warning signs found. Do not open this file unless you can explain each of them.",
    MEDIUM: "Some things in this file deserve a closer look before you open it.",
    NOTE: "These checks found no warning signs. That does not mean the file is safe.",
    "incomplete": "Some checks did not finish, so this report is incomplete. Treat the file with caution.",
}
