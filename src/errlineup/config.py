"""Settings from the [tool.errlineup] table of the nearest pyproject.toml."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path
from typing import Any, get_args, get_type_hints

APIS = ("ollama", "openai")


class ConfigError(Exception):
    """The settings can't be used."""


@dataclass
class Config:
    """There is no setting for remote hosts on purpose.

    A cloned project's pyproject.toml must not be able to send your code anywhere. Only a person can, by
    passing --allow-remote.
    """

    exclude: list[str] = field(default_factory=list)
    logs: bool = True
    strict: bool = False
    baseline: str | None = None
    api: str = "ollama"
    model: str | None = None
    url: str | None = None


def load(start: Path) -> Config:
    """Read the nearest pyproject.toml at or above `start`. No file or no table means the defaults."""
    folder = start.resolve()
    folder = folder if folder.is_dir() else folder.parent
    for place in (folder, *folder.parents):
        file = place / "pyproject.toml"
        if file.is_file():
            return _read(file)
    return Config()


def _read(file: Path) -> Config:
    try:
        table = tomllib.loads(file.read_text(encoding="utf-8")).get("tool", {}).get("errlineup", {})
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigError(f"can't read {file}: {exc}") from exc
    if not isinstance(table, dict):
        raise ConfigError(f"{file}: tool.errlineup must be a table, got {table!r}")
    known = {f.name for f in fields(Config)}
    for key, value in table.items():
        if key not in known:
            raise ConfigError(f"{file}: unknown setting {key!r}. Known settings: {', '.join(sorted(known))}")
        _check(file, key, value)
    config = Config(**table)
    if config.baseline:
        config.baseline = str(file.parent / config.baseline)
    return config


def _check(file: Path, key: str, value: Any) -> None:
    if key == "exclude":
        good = isinstance(value, list) and all(isinstance(v, str) for v in value)
        expected = "a list of patterns"
    elif key == "api":
        good, expected = value in APIS, " or ".join(APIS)
    else:
        hint = get_type_hints(Config)[key]
        kind = next(t for t in (*get_args(hint), hint) if t in (bool, str))
        good, expected = isinstance(value, kind), "true or false" if kind is bool else "text"
    if not good:
        raise ConfigError(f"{file}: {key} must be {expected}, got {value!r}")
