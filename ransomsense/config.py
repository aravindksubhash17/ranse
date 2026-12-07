"""Strict, small JSON configuration; thresholds are demo defaults, not accuracy claims."""

import json
import math
from dataclasses import asdict, dataclass, fields
from pathlib import Path

MAX_EVENTS = 20_000


@dataclass(frozen=True)
class Config:
    window_seconds: float = 10.0
    debounce_seconds: float = 0.25
    min_events: int = 60
    min_rate: float = 6.0
    min_renames: int = 12
    min_deletes: int = 12
    min_folders: int = 3
    min_unusual_extensions: int = 8
    cooldown_seconds: float = 15.0
    unusual_extensions: tuple[str, ...] = (".locked", ".encrypted", ".crypt", ".ransom", ".rsdemo")

    def __post_init__(self):
        for name in ("min_events", "min_renames", "min_deletes", "min_folders", "min_unusual_extensions"):
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= MAX_EVENTS:
                raise ValueError(f"{name} must be an integer from 1 to {MAX_EVENTS}.")
        for name, low, high in (("window_seconds", 1, 120), ("debounce_seconds", 0, 2),
                                ("min_rate", 0.01, MAX_EVENTS), ("cooldown_seconds", 0, 3600)):
            value = getattr(self, name)
            if type(value) not in (int, float) or not low <= value <= high or not math.isfinite(value):
                raise ValueError(f"{name} must be a finite number from {low} to {high}.")
        if self.min_folders > 32:
            raise ValueError("min_folders cannot exceed the 32-folder selection limit.")
        if self.min_rate * self.window_seconds > MAX_EVENTS:
            raise ValueError("min_rate times window_seconds cannot exceed the 20,000-event window capacity.")
        extensions = self.unusual_extensions
        if not isinstance(extensions, (tuple, list)) or not extensions or len(extensions) > 100:
            raise ValueError("unusual_extensions must be a nonempty list of suffixes.")
        if any(not isinstance(x, str) or len(x) > 32 or not x.startswith(".") or
               len(x) < 2 or not x[1:].isalnum() for x in extensions):
            raise ValueError("Each unusual extension must be a dot followed by letters or digits.")
        object.__setattr__(self, "unusual_extensions", tuple(x.lower() for x in extensions))

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("Configuration must be a JSON object.")
        unknown = set(data) - {f.name for f in fields(cls)}
        if unknown:
            raise ValueError(f"Unknown configuration setting(s): {', '.join(sorted(unknown))}")
        return cls(**data)

    @classmethod
    def load(cls, path: Path | str | None = None):
        if path is None:
            return cls()
        try:
            with open(path, encoding="utf-8-sig") as source:
                return cls.from_dict(json.load(source))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise ValueError(f"Cannot load configuration: {exc}") from exc

    def to_dict(self):
        return asdict(self)
