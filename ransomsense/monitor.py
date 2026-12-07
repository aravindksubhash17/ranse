"""Watchdog lifecycle and bounded worker pipeline; no Tk calls from threads."""

import queue
import threading
import time
from collections import deque

from watchdog.events import FileSystemEventHandler
from watchdog.observers import Observer

from .config import MAX_EVENTS
from .detector import RuleDetector
from .events import Normalizer, utc_now
from .features import FeatureWindow
from .folders import FolderScope, validate_log_directory
from .local_log import JsonLog, default_log_dir


class Collector(FileSystemEventHandler):
    def __init__(self, pending, lost):
        self.pending, self.lost = pending, lost

    def on_any_event(self, event):
        if event.event_type == "events_lost":
            self.lost.set()
        elif not event.is_directory and event.event_type in ("created", "modified", "deleted", "moved"):
            try:
                self.pending.put_nowait((event, time.monotonic(), utc_now()))
            except queue.Full:
                self.lost.set()

    def on_events_lost(self, event):
        self.lost.set()


class Monitor:
    def __init__(self, config, log_dir=None):
        self.config = config
        self.log_dir = validate_log_directory(log_dir or default_log_dir())
        self.log_path = None
        self._lock = threading.Lock()
        self._lifecycle = threading.Lock()
        self._worker = self._observer = None
        self._observer_threads = ()
        self._stop = threading.Event()
        self._messages = deque(maxlen=200)
        self._status = "stopped"
        self._error = None
        self._features = FeatureWindow(config).snapshot(time.monotonic())
        self._accepted = self._alert_count = 0

    def snapshot(self):
        with self._lock:
            return {"status": self._status, "error": self._error, "features": self._features,
                    "accepted": self._accepted, "alerts": self._alert_count,
                    "active": bool((self._worker and self._worker.is_alive()) or self._live_observer_threads())}

    def drain_messages(self):
        with self._lock:
            result = list(self._messages)
            self._messages.clear()
            return result

    def _message(self, record):
        with self._lock:
            self._messages.append(record)

    def _live_observer_threads(self):
        threads = set(self._observer_threads)
        if self._observer:
            threads.add(self._observer)
        return [thread for thread in threads if thread.is_alive()]

    def start(self, paths):
        with self._lifecycle:
            if (self._worker and self._worker.is_alive()) or self._live_observer_threads():
                raise RuntimeError("Monitoring threads are still running; stop them before starting again.")
            scope = FolderScope(paths)
            self.log_dir = validate_log_directory(self.log_dir)
            if any(self.log_dir.is_relative_to(root.resolve()) or root.resolve().is_relative_to(self.log_dir)
                   for root in scope.roots):
                raise ValueError("The log folder must be outside all selected monitoring folders.")
            log = JsonLog(self.log_dir)
            observer = Observer()
            self._observer = observer  # Retain ownership even if startup cleanup fails.
            self._observer_threads = ()
            pending = queue.Queue(maxsize=MAX_EVENTS)
            lost = threading.Event()
            try:
                log.write({"type": "session", "timestamp": utc_now(), "folders": list(scope.aliases.values()),
                           "recursive": False, "config": self.config.to_dict(), "prototype": True})
                handler = Collector(pending, lost)
                for path in scope.roots:
                    observer.schedule(handler, str(path), recursive=False)
                observer.start()
                emitters = tuple(observer.emitters)
                readers = tuple(getattr(getattr(e, "_reader", None), "_reader_thread", None) for e in emitters)
                self._observer_threads = (observer, *emitters, *(r for r in readers if r is not None))
                scope.check_health()
            except Exception:
                observer.stop()
                if observer.ident:
                    observer.join(timeout=5)
                log.close()
                raise
            self._stop.clear()
            self.log_path = log.path
            with self._lock:
                self._status, self._error = "monitoring", None
                self._accepted = self._alert_count = 0
                self._features = FeatureWindow(self.config).snapshot(time.monotonic())
                self._messages.clear()
            self._worker = threading.Thread(target=self._run, args=(scope, observer, pending, lost, log),
                                            name="RansomSense-analysis", daemon=True)
            self._worker.start()

    def stop(self):
        with self._lifecycle:
            worker = self._worker
            if worker and worker.is_alive():
                with self._lock:
                    if self._status != "failed":
                        self._status = "stopping"
                self._stop.set()
                worker.join(timeout=8)
            if worker and worker.is_alive():
                raise RuntimeError("Monitoring has not stopped yet; keep the app open and try Stop again.")
            # A failed worker may have exited while a driver thread was still alive.
            if self._live_observer_threads():
                self._observer.stop()
                for thread in self._live_observer_threads():
                    thread.join(timeout=1)
                if self._live_observer_threads():
                    raise RuntimeError("Observer threads have not stopped; keep the app open and retry Stop.")

    def _run(self, scope, observer, pending, lost, log):
        normalizer = Normalizer(scope, self.config)
        window, detector = FeatureWindow(self.config), RuleDetector(self.config)
        next_health = 0
        error = None
        try:
            while not self._stop.is_set():
                now = time.monotonic()
                if lost.is_set():
                    raise RuntimeError("Event queue overflow or OS event loss; monitoring stopped. Reduce the watched workload.")
                if now >= next_health:
                    scope.check_health()
                    if not observer.is_alive() or any(not emitter.is_alive() for emitter in observer.emitters):
                        raise RuntimeError("The file-system observer stopped unexpectedly.")
                    # watchdog 7.1.1 uses a separate Windows native-reader thread.
                    # Keep this version-scoped check when upgrading the pinned dependency.
                    for emitter in observer.emitters:
                        reader = getattr(getattr(emitter, "_reader", None), "_reader_thread", None)
                        if reader is None or not reader.is_alive():
                            raise RuntimeError("The Windows native event reader stopped unexpectedly.")
                    next_health = now + 0.5
                try:
                    raw, observed, stamp = pending.get(timeout=0.1)
                except queue.Empty:
                    raw = None
                if raw is not None:
                    event = normalizer.normalize(raw, observed, stamp)
                    if event:
                        window.add(event)
                        log.write(event.record())
                        with self._lock:
                            self._accepted += 1
                    # Evaluate the observed timeline even if disk/CPU delayed processing.
                    features = window.snapshot(observed)
                    alert = detector.evaluate(features, observed)
                else:
                    # Only advance to wall-clock "now" once the queue has caught up.
                    features = window.snapshot(time.monotonic())
                    alert = None
                if alert:
                    log.write(alert.record())
                    with self._lock:
                        self._alert_count += 1
                    self._message(alert.record())
                with self._lock:
                    self._features = features
        except Exception as exc:
            error = f"Monitoring failed: {exc}"
            # Exception text may include absolute paths, so do not persist it.
            try:
                log.write({"type": "error", "timestamp": utc_now(), "category": type(exc).__name__,
                           "message": "Monitoring stopped; see the application error for details."})
            except Exception:
                pass  # A log failure must still reach the UI.
        finally:
            try:
                observer.stop()
                observer.join(timeout=5)
            except Exception as exc:
                error = f"Observer shutdown failed: {exc}. Keep the app open and retry Stop."
            if self._live_observer_threads() and not error:
                error = "The observer did not stop; keep the app open and retry Stop before another session."
            try:
                log.write({"type": "status", "timestamp": utc_now(), "status": "failed" if error else "stopped",
                           "pending_events_discarded": pending.qsize()})
                log.close()
            except Exception as exc:
                error = error or f"Cannot finish the local log: {exc}"
                try:
                    log.close()
                except Exception:
                    pass
            with self._lock:
                self._status, self._error = ("failed", error) if error else ("stopped", None)
            if error:
                self._message({"type": "error", "message": error})
