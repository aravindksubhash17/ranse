import builtins
import json
import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from ransomsense.config import Config
from ransomsense.local_log import JsonLog
from ransomsense.monitor import Collector, Monitor
from watchdog.events import FileMovedEvent, FileModifiedEvent


class StubObserver:
    """Inject a driver that cannot finish shutdown; no real thread can safely be hung in a test."""
    def __init__(self):
        self.alive = True
        self.emitters = ()
        self.ident = 1

    def is_alive(self):
        return self.alive

    def stop(self):
        pass

    def join(self, timeout=None):
        pass


def wait_for(predicate, timeout=6):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return
        time.sleep(0.03)
    raise AssertionError("Timed out waiting for the expected monitoring result")


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="RansomSense-Test-")
        self.base = Path(self.temp.name)
        self.watched = self.base / "watched"
        self.watched.mkdir()
        self.monitor = Monitor(Config(), self.base / "logs")

    def tearDown(self):
        self.monitor.stop()
        self.temp.cleanup()

    def records(self):
        return [json.loads(line) for line in self.monitor.log_path.read_text(encoding="utf-8").splitlines()]

    def test_real_create_modify_rename_delete_stop_and_restart(self):
        self.monitor.start([self.watched])
        file = self.watched / "example.txt"
        file.write_text("CONTENT_MUST_NOT_APPEAR", encoding="utf-8")
        wait_for(lambda: self.monitor.snapshot()["features"].creates >= 1)
        time.sleep(0.3)
        file.write_text("CONTENT_MUST_NOT_APPEAR_2", encoding="utf-8")
        wait_for(lambda: self.monitor.snapshot()["features"].modifies >= 1)
        renamed = file.with_suffix(".md")
        file.rename(renamed)
        wait_for(lambda: self.monitor.snapshot()["features"].renames >= 1)
        renamed.unlink()
        wait_for(lambda: self.monitor.snapshot()["features"].deletes >= 1)
        self.monitor.stop()
        self.assertEqual(self.monitor.snapshot()["status"], "stopped")
        log = self.monitor.log_path.read_text(encoding="utf-8")
        self.assertNotIn("CONTENT_MUST_NOT_APPEAR", log)
        self.assertNotIn(str(self.watched), log)
        kinds = {r["kind"] for r in self.records() if r["type"] == "event"}
        self.assertEqual(kinds, {"create", "modify", "rename", "delete"})
        file.write_text("after-stop", encoding="utf-8")
        time.sleep(0.2)
        self.assertEqual(self.monitor.log_path.read_text(encoding="utf-8"), log)
        self.monitor.start([self.watched])
        self.assertEqual(self.monitor.snapshot()["status"], "monitoring")
        self.assertEqual(self.monitor.snapshot()["features"].total, 0)

    def test_detection_never_opens_existing_watched_file(self):
        sentinel = self.watched / "keep.txt"
        sentinel.write_bytes(b"keep this content exactly")
        before = sentinel.stat()
        original_open = builtins.open

        def guarded_open(path, *args, **kwargs):
            if isinstance(path, (str, Path)) and Path(path).parent == self.watched:
                raise AssertionError("Detection opened watched file contents")
            return original_open(path, *args, **kwargs)

        with patch("builtins.open", side_effect=guarded_open):
            self.monitor.start([self.watched])
            time.sleep(0.3)
            self.monitor.stop()
        self.assertEqual(sentinel.read_bytes(), b"keep this content exactly")
        self.assertEqual(sentinel.stat().st_mtime_ns, before.st_mtime_ns)

    def test_log_inside_watch_and_missing_selection_fail_readably(self):
        with self.assertRaisesRegex(ValueError, "log"):
            Monitor(Config(), self.watched).start([self.watched])
        with self.assertRaisesRegex(ValueError, "exist"):
            self.monitor.start([self.base / "missing"])
        self.assertNotEqual(self.monitor.snapshot()["status"], "monitoring")

    def test_logging_failure_stops_and_surfaces_error(self):
        self.monitor.start([self.watched])
        with patch.object(JsonLog, "write", side_effect=OSError("disk full")):
            (self.watched / "trigger.txt").write_text("demo", encoding="utf-8")
            wait_for(lambda: self.monitor.snapshot()["status"] == "failed")
            self.assertIn("disk full", self.monitor.snapshot()["error"])

    def test_deleted_watched_folder_surfaces_failure(self):
        self.monitor.start([self.watched])
        self.watched.rmdir()
        wait_for(lambda: self.monitor.snapshot()["status"] == "failed")

    def test_log_rotation_preserves_parseable_metadata(self):
        log = JsonLog(self.base / "rotation", max_bytes=150, backups=2)
        for i in range(15):
            log.write({"type": "status", "sequence": i, "message": "test rotation"})
        log.close()
        paths = list((self.base / "rotation").iterdir())
        self.assertEqual(len(paths), 3)
        for path in paths:
            for line in path.read_text(encoding="utf-8").splitlines():
                self.assertEqual(json.loads(line)["type"], "status")

    def test_network_and_device_log_destinations_are_rejected(self):
        for path in (r"\\server\share\logs", r"\\?\C:\logs"):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "local"):
                Monitor(Config(), path)

    def test_log_reparse_ancestor_is_rejected_before_writing(self):
        # Host forbids creating some native link fixtures; inject only the attribute read.
        from ransomsense import folders
        original = Path.lstat

        def attrs(path, *args, **kwargs):
            if path == self.base / "alias":
                return SimpleNamespace(st_file_attributes=0x400, st_mode=0o40755)
            return original(path, *args, **kwargs)

        with patch.object(Path, "lstat", attrs):
            with self.assertRaisesRegex(ValueError, "reparse|link|junction"):
                Monitor(Config(), self.base / "alias" / "logs")
        self.assertFalse((self.base / "alias").exists())

    def test_observer_left_alive_blocks_restart_and_allows_stop_retry(self):
        stub = StubObserver()
        self.monitor._observer = stub
        with self.assertRaisesRegex(RuntimeError, "stop|running"):
            self.monitor.start([self.watched])
        with self.assertRaisesRegex(RuntimeError, "stop"):
            self.monitor.stop()
        stub.alive = False
        self.monitor.stop()
        self.monitor.start([self.watched])
        self.assertEqual(self.monitor.snapshot()["status"], "monitoring")

    def test_dead_native_reader_is_detected_even_with_live_emitter(self):
        self.monitor.start([self.watched])
        emitter = next(iter(self.monitor._observer.emitters))
        # A native thread failure cannot be safely forced via real filesystem faults.
        with patch.object(emitter._reader._reader_thread, "is_alive", return_value=False):
            wait_for(lambda: self.monitor.snapshot()["status"] == "failed")
            self.assertIn("reader", self.monitor.snapshot()["error"].lower())

    def test_delayed_queue_still_alerts_on_observed_time_window(self):
        self.monitor.start([self.watched])
        emitter = next(iter(self.monitor._observer.emitters))
        handler = next(iter(self.monitor._observer._handlers[emitter.watch]))
        observed = time.monotonic() - 30
        for i in range(60):
            path = str(self.watched / f"late{i}.txt")
            raw = FileMovedEvent(path, path + ".rsdemo") if i < 12 else FileModifiedEvent(path)
            handler.pending.put((raw, observed + i / 100, "2026-12-07T12:00:00+00:00"))
        wait_for(lambda: self.monitor.snapshot()["accepted"] == 60)
        self.assertGreater(self.monitor.snapshot()["alerts"], 0)
        wait_for(lambda: self.monitor.snapshot()["features"].total == 0)

    def test_collector_queue_overflow_stops_monitoring(self):
        self.monitor.start([self.watched])
        emitter = next(iter(self.monitor._observer.emitters))
        handler = next(iter(self.monitor._observer._handlers[emitter.watch]))
        full = queue.Queue(maxsize=1)
        full.put(object())
        Collector(full, handler.lost).on_any_event(FileModifiedEvent(str(self.watched / "overload.txt")))
        wait_for(lambda: self.monitor.snapshot()["status"] == "failed")
        self.assertIn("overflow", self.monitor.snapshot()["error"])

    def test_driver_cleanup_error_is_visible_and_shutdown_can_be_retried(self):
        self.monitor.start([self.watched])
        with patch.object(self.monitor._observer, "stop", side_effect=OSError("driver shutdown failed")):
            self.monitor._stop.set()
            wait_for(lambda: self.monitor.snapshot()["status"] == "failed")
            self.assertIn("shutdown", self.monitor.snapshot()["error"])
        self.monitor.stop()
        self.assertFalse(self.monitor._live_observer_threads())


if __name__ == "__main__":
    unittest.main()
