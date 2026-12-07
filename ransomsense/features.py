"""Bounded sliding-window features derived exclusively from event metadata."""

from collections import Counter, deque
from dataclasses import asdict, dataclass
from pathlib import PurePath

from .config import MAX_EVENTS


@dataclass(frozen=True)
class Features:
    total: int
    creates: int
    modifies: int
    renames: int
    deletes: int
    folders: int
    extension_changes: int
    unusual_extensions: int
    rate: float
    window_seconds: float

    def record(self):
        return asdict(self)


class FeatureWindow:
    def __init__(self, config):
        self.config = config
        self.events = deque()
        self.counts, self.folder_counts = Counter(), Counter()
        self.changed = self.unusual = 0

    def _adjust(self, event, delta):
        self.counts[event.kind] += delta
        for folder in {event.folder, event.dest_folder} - {None}:
            self.folder_counts[folder] += delta
            if not self.folder_counts[folder]:
                del self.folder_counts[folder]
        if event.kind == "rename":
            old = PurePath(event.path).suffix.lower()
            new = PurePath(event.dest_path).suffix.lower()
            if old != new:
                self.changed += delta
                if new in self.config.unusual_extensions:
                    self.unusual += delta

    def _expire(self, now):
        while self.events and self.events[0].monotonic <= now - self.config.window_seconds:
            self._adjust(self.events.popleft(), -1)

    def add(self, event):
        self._expire(event.monotonic)
        if len(self.events) >= MAX_EVENTS:
            raise RuntimeError("Analysis window capacity exceeded; monitoring cannot account for all activity.")
        self.events.append(event)
        self._adjust(event, 1)

    def snapshot(self, now):
        self._expire(now)
        total = len(self.events)
        counts = self.counts
        return Features(total, counts["create"], counts["modify"], counts["rename"], counts["delete"],
                        len(self.folder_counts), self.changed, self.unusual, total / self.config.window_seconds,
                        self.config.window_seconds)
