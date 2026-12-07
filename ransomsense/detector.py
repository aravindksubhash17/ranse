"""Transparent multi-signal demonstration rules. No model or malware verdict."""

from dataclasses import dataclass

from .events import utc_now


@dataclass(frozen=True)
class Alert:
    timestamp: str
    level: str
    reasons: tuple[str, ...]
    features: object

    def record(self):
        return {"type": "alert", "timestamp": self.timestamp, "level": self.level,
                "reasons": list(self.reasons), "features": self.features.record()}


class RuleDetector:
    def __init__(self, config):
        self.config = config
        self.last_at = float("-inf")
        self.last_level = 0

    def evaluate(self, f, now):
        c = self.config
        burst = f.total >= c.min_events and f.rate >= c.min_rate
        rename, delete = f.renames >= c.min_renames, f.deletes >= c.min_deletes
        breadth = f.folders >= c.min_folders
        unusual = f.unusual_extensions >= c.min_unusual_extensions
        if not burst or not (rename or delete or breadth):
            return None
        high = rename and (unusual or delete)
        level = 2 if high else 1
        if now - self.last_at < c.cooldown_seconds and level <= self.last_level:
            return None
        reasons = [f"{f.total} events in {c.window_seconds:g}s ({f.rate:.1f}/s); "
                   f"burst thresholds {c.min_events} events and {c.min_rate:g}/s."]
        if rename:
            reasons.append(f"{f.renames} renames (threshold {c.min_renames}).")
        if delete:
            reasons.append(f"{f.deletes} deletions (threshold {c.min_deletes}).")
        if breadth:
            reasons.append(f"{f.folders} selected folders affected (threshold {c.min_folders}).")
        if unusual:
            reasons.append(f"{f.unusual_extensions} renames to configured unusual suffixes "
                           f"(threshold {c.min_unusual_extensions}); not proof of encryption.")
        self.last_at, self.last_level = now, level
        return Alert(utc_now(), "high" if high else "medium", tuple(reasons), f)
