"""Make text from tools and from the model safe to show and to pass on."""
import re
import unicodedata

# Terminal escape sequences: OSC and similar strings, CSI, then two-byte ones.
ESCAPES = re.compile(r"\x1b[\]PX^_].*?(?:\x07|\x1b\\|$)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b.?", re.S)
# Markers that a chat template or a tool-call parser would act on.
MARKERS = re.compile(r"<(?=\s*(?:\||/?\s*(?:think|tool|function|parameter|param|system|im_)))", re.I)


def spells(text, i):
    """True for an invisible character that Persian, Urdu or an Indian language needs in the middle of a word."""
    return text[i] in "\u200c\u200d" and all("\u0620" <= c <= "\u0dff" for c in (text[i - 1:i] or " ") + (text[i + 1:i + 2] or " "))


def clean(text):
    """Remove terminal escapes, control characters and invisible characters."""
    text = ESCAPES.sub("", text.replace("\r\n", "\n"))
    return "".join(c for i, c in enumerate(text) if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co") or spells(text, i))


def line(text, limit=300):
    """Clean text and put it on one line."""
    text = " ".join(clean(str(text)).split())
    return text if len(text) <= limit else text[:limit - 1] + "…"


def defuse(text):
    """Clean text and break anything that looks like the model's own control markers."""
    return MARKERS.sub("‹", clean(text))


def excerpt(text, limit):
    """Keep the start and the end of a long text."""
    if len(text) <= limit:
        return text
    head, tail = text[:limit * 2 // 3], text[-(limit // 3):]
    return f"{head}\n[... {len(text) - len(head) - len(tail)} characters left out ...]\n{tail}"
