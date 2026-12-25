"""Settings, and the models that this system can use."""
import json
import os
import tempfile
import tomllib
from pathlib import Path

SYSTEM = Path("/etc/valcon-ai/config.toml")
USER = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "valcon-ai/config.toml"
MODELS = Path("/usr/share/valcon-ai/models.toml")
MODEL_DIRS = [Path("/usr/share/valcon-ai/models"),
              Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "valcon-ai/models"]

DEFAULTS = {"name": "Hakyon", "model": "standard", "context": 12288, "threads": 0,
            "effort": "medium", "rate_limit": 50, "tool_timeout": 60, "free_memory": 10,
            "graphics_card": False}
LIMITS = {"context": (4096, 262144), "threads": (0, 1024), "rate_limit": (1, 10000), "tool_timeout": (1, 1440),
          "free_memory": (0, 1440)}
EFFORTS = {"low": "quick, short answers",
           "medium": "the usual balance",
           "high": "thinks before it answers; better on hard questions, and several times slower"}
RESTART = ("model", "context", "threads", "free_memory", "graphics_card")  # the model server has to be started again for these
ABOUT = {  # setting: (what it is called, what it does)
    "model": ("Model", "which model answers"),
    "effort": ("Effort", "low, medium or high: how hard it works on an answer"),
    "free_memory": ("Free the memory after", "minutes without a question; 0 keeps the model loaded"),
    "context": ("Length of a conversation", "tokens kept in mind, 4096 to 262144; more needs more memory"),
    "threads": ("Processor cores", "0 uses every physical core"),
    "graphics_card": ("Use the graphics card", "on or off: puts as much of the model as fits in the card's memory"),
    "rate_limit": ("Scan speed", "the most requests a second that a scan may send"),
    "tool_timeout": ("Time limit for a command", "minutes before a command or scan is stopped"),
    "name": ("Name", "what the assistant calls itself"),
}


class ConfigError(Exception):
    pass


def check(key, value):
    """Raise ConfigError for a setting that does not exist or a value that it cannot have."""
    if key not in DEFAULTS:
        raise ConfigError(f"unknown setting {key!r}")
    if type(value) is not type(DEFAULTS[key]):
        raise ConfigError(f"{key} has the wrong kind of value")
    low, high = LIMITS.get(key, (None, None))
    if low is not None and not low <= value <= high:
        raise ConfigError(f"{key} must be between {low} and {high}")
    if key == "effort" and value not in EFFORTS:
        raise ConfigError(f"effort must be one of: {', '.join(EFFORTS)}")


def app_names():
    """What Valcon's apps are called and were called before: {"store": {"name": "Matjon", "word": "Store", "old": [...]}}.
    The desktop brings the list. Without it nothing is renamed."""
    # The second place is the list in the source tree, for the tests. An installed file has no folder that far up.
    here = Path(__file__).resolve().parents
    files = [Path("/usr/lib/valcon/names.json")] + [folder / "desktops/kde/includes/usr/lib/valcon/names.json" for folder in here[6:7]]
    for file in files:
        try:
            return json.loads(file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
    return {}


def load(paths=(SYSTEM, USER)):
    config = dict(DEFAULTS)
    before = app_names().get("ai", {}).get("old", [])
    for path in paths:
        try:
            values = tomllib.loads(path.read_text())
        except FileNotFoundError:
            continue
        except (OSError, ValueError) as e:
            raise ConfigError(f"{path}: {e}") from e
        # "thinking" was the setting before effort existed.
        if "thinking" in values and values.pop("thinking") is True:
            values.setdefault("effort", "high")
        # A file from before the assistant got its own name still has the old one, which nobody chose.
        if values.get("name") in before:
            del values["name"]
        for key, value in values.items():
            try:
                check(key, value)
            except ConfigError as e:
                raise ConfigError(f"{path}: {e}") from e
            config[key] = value
    return config


def save(key, value, path=None):
    """Keep a setting for this user. The other lines of their file stay as they are."""
    check(key, value)
    path = path or USER
    try:
        lines = path.read_text().splitlines()
    except FileNotFoundError:
        lines = []
    load([path])  # a file that is broken already is not rewritten
    drop = {key, "thinking"} if key == "effort" else {key}
    kept = [line for line in lines if line.split("=", 1)[0].strip() not in drop]
    text = "\n".join([*kept, f"{key} = {json.dumps(value)}"]) + "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False) as f:
        f.write(text)
    os.replace(f.name, path)


def value(key, text):
    """A setting's value from what the user typed."""
    if key not in DEFAULTS:
        raise ConfigError(f"unknown setting {key!r}. Settings: {', '.join(ABOUT)}")
    if type(DEFAULTS[key]) is int:
        if not text.strip().isdigit():
            raise ConfigError(f"{key} needs a number")
        return int(text)
    if type(DEFAULTS[key]) is bool:
        if text.strip().lower() not in ("on", "off"):
            raise ConfigError(f"{key} is on or off")
        return text.strip().lower() == "on"
    return text.strip().lower() if key == "effort" else text.strip()


def shown(value):
    """A setting's value as the user types it."""
    return ("off", "on")[value] if type(value) is bool else value


def models():
    return tomllib.loads(MODELS.read_text())


def template_path(name):
    """The chat template for a model, or None to use the one inside its file."""
    file = "/" not in name and models().get(name, {}).get("template")
    return MODELS.parent / "templates" / file if file else None


def model_title(name, key="title"):
    """The name to show. A model that the list no longer has keeps its own name."""
    return Path(name).stem if "/" in name else models().get(name, {}).get(key, name)


def model_path(name):
    """Return the file for a model name or path, or raise ConfigError."""
    if "/" in name:
        path = Path(name).expanduser()
        if path.is_file():
            return path
        raise ConfigError(f"There is no model file at {path}")
    known = models()
    if name not in known:
        raise ConfigError(f"Unknown model {name!r}. Choose from: {', '.join(known)}")
    for folder in MODEL_DIRS:
        if (folder / known[name]["file"]).is_file():
            return folder / known[name]["file"]
    raise ConfigError(f"The {name} model is not on this system. Get it in Settings, or run: valcon-ai model get {name}")
