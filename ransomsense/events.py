"""Normalize watchdog events into metadata scoped to explicitly selected folders."""

from collections import OrderedDict
from dataclasses import dataclass
from datetime import datetime, timezone

from .config import MAX_EVENTS


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


@dataclass(frozen=True)
class Event:
    timestamp: str
    monotonic: float
    kind: str
    folder: str
    path: str
    dest_folder: str | None = None
    dest_path: str | None = None

    def record(self):
        return {"type": "event", "timestamp": self.timestamp, "kind": self.kind,
                "folder": self.folder, "path": self.path, "dest_folder": self.dest_folder,
                "dest_path": self.dest_path}


class Normalizer:
    def __init__(self, scope, config):
        self.scope, self.config = scope, config
        self.last = OrderedDict()

    def normalize(self, raw, now, timestamp=None):
        if raw.is_directory or raw.event_type not in ("created", "modified", "deleted", "moved"):
            return None
        src = self.scope.locate(raw.src_path)
        dst = self.scope.locate(getattr(raw, "dest_path", None))
        kinds = {"created": "create", "modified": "modify", "deleted": "delete", "moved": "rename"}
        kind = kinds[raw.event_type]
        if kind == "rename":
            if not src and dst:
                src, dst, kind = dst, None, "create"
            elif src and not dst:
                kind = "delete"
        else:
            dst = None
        if not src:
            return None
        key = src
        signature = (kind, dst)
        previous = self.last.get(key)
        if previous and previous[0] == signature and now - previous[1] < self.config.debounce_seconds:
            return None
        self.last[key] = (signature, now)
        self.last.move_to_end(key)
        if dst:
            self.last.pop(dst, None)
        while len(self.last) > MAX_EVENTS:
            self.last.popitem(last=False)
        return Event(timestamp or utc_now(), now, kind, *src, *(dst or (None, None)))
