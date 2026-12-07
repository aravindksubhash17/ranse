"""Local per-session JSONL logs, bounded per session; no file bodies or absolute watch paths."""

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path


def default_log_dir():
    base = os.environ.get("LOCALAPPDATA")
    return Path(base) / "RansomSense" / "logs" if base else Path.home() / "RansomSense-Logs"


class JsonLog:
    def __init__(self, directory, max_bytes=2_000_000, backups=3):
        directory = Path(directory)
        directory.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
        self.path = directory / f"session-{stamp}-{uuid.uuid4().hex[:10]}.jsonl"
        self.max_bytes, self.backups = max_bytes, backups
        self.stream = open(self.path, "xb")
        self.size = 0

    def write(self, record):
        data = (json.dumps(record, ensure_ascii=True, allow_nan=False) + "\n").encode("utf-8")
        if self.size and self.size + len(data) > self.max_bytes:
            self.stream.close()
            for index in range(self.backups, 0, -1):
                source = self.path if index == 1 else Path(f"{self.path}.{index - 1}")
                if source.exists():
                    source.replace(Path(f"{self.path}.{index}"))
            self.stream = open(self.path, "xb")
            self.size = 0
        self.stream.write(data)
        self.stream.flush()
        self.size += len(data)

    def close(self):
        self.stream.close()
