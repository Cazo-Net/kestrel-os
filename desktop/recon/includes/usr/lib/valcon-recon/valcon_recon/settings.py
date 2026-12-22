"""What the user sets once for all clients: the look of reports, and the CAZO server."""
import json
import os
import re
from pathlib import Path

PATH = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "valcon-recon/settings.json"
DEFAULTS = {"company": "", "tester": "", "contact": "", "logo": "", "colour": "#C46618", "server": ""}


def load():
    try:
        saved = json.loads(PATH.read_text())
    except (OSError, ValueError):
        saved = {}
    found = {k: saved[k] if isinstance(saved, dict) and isinstance(saved.get(k), str) else v for k, v in DEFAULTS.items()}
    if not re.fullmatch(r"#[0-9A-Fa-f]{6}", found["colour"]):
        found["colour"] = DEFAULTS["colour"]
    return found


def save(values):
    PATH.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp = PATH.with_suffix(".new")
    tmp.write_text(json.dumps(values, indent=1, ensure_ascii=False))
    tmp.replace(PATH)
