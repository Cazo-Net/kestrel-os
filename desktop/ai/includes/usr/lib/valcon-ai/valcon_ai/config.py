"""Settings, and the models that this system can use."""
import os
import tomllib
from pathlib import Path

SYSTEM = Path("/etc/valcon-ai/config.toml")
USER = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "valcon-ai/config.toml"
MODELS = Path("/usr/share/valcon-ai/models.toml")
MODEL_DIRS = [Path("/usr/share/valcon-ai/models"),
              Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "valcon-ai/models"]

DEFAULTS = {"name": "Valcon AI", "model": "standard", "context": 12288, "threads": 0,
            "thinking": False, "rate_limit": 50, "tool_timeout": 60, "free_memory": 10}
LIMITS = {"context": (4096, 262144), "threads": (0, 1024), "rate_limit": (1, 10000), "tool_timeout": (1, 1440),
          "free_memory": (0, 1440)}


class ConfigError(Exception):
    pass


def load(paths=(SYSTEM, USER)):
    config = dict(DEFAULTS)
    for path in paths:
        try:
            values = tomllib.loads(path.read_text())
        except FileNotFoundError:
            continue
        except (OSError, tomllib.TOMLDecodeError) as e:
            raise ConfigError(f"{path}: {e}") from e
        for key, value in values.items():
            if key not in DEFAULTS:
                raise ConfigError(f"{path}: unknown setting {key!r}")
            if type(value) is not type(DEFAULTS[key]):
                raise ConfigError(f"{path}: {key} has the wrong kind of value")
            low, high = LIMITS.get(key, (None, None))
            if low is not None and not low <= value <= high:
                raise ConfigError(f"{path}: {key} must be between {low} and {high}")
            config[key] = value
    return config


def models():
    return tomllib.loads(MODELS.read_text())


def template_path(name):
    """The chat template for a model, or None to use the one inside its file."""
    file = "/" not in name and models().get(name, {}).get("template")
    return MODELS.parent / "templates" / file if file else None


def model_title(name, key="title"):
    return Path(name).stem if "/" in name else models()[name][key]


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
    raise ConfigError(f"The {name} model is not on this system. Run: valcon-ai model get {name}")
