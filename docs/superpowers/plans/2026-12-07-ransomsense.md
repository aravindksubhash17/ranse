# RansomSense Implementation Plan

> **For agentic workers:** Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox syntax for tracking.

**Goal:** Deliver a safe local Windows metadata-monitoring student prototype.
**Architecture:** Explicit non-recursive watchdog watches feed a bounded analysis worker. Tkinter displays status, window counts and explainable alerts; a separate disposable-file simulator supports controlled demonstrations.
**Tech Stack:** Python 3.12, Tkinter 8.6, watchdog 7.1.1, standard-library unittest.
**Spec:** `docs/design.md`, derived from the user's pasted specification.

## Global constraints
- No content reads for detection, malware, automatic response actions, network runtime or model claims.
- Monitor explicit normal local folders only, with visible Start/Stop controls.
- Simulator writes only its newly created confirmed sandbox and owned disposable files.
- Actual validation results only; unknown accuracy remains unknown.

## Review focus
- Directory replacement, junctions, symlinks and hard links must not redirect simulator writes (task 3).
- Duplicate events must not hide delete/recreate cycles (task 1).
- Disk/log failures, queue overflow, and dead observer threads must surface as failures (task 2).
- Start/stop/restart and closing during background activity must not leave observers running (tasks 2/4).
- Boundary moves and invalid configuration must not broaden scope or silently disable detection (tasks 1/2).

### Task 1: Metadata pipeline
Files: `config.py`, `folders.py`, `events.py`, `features.py`, `detector.py`; `tests/test_pipeline.py`.
Interfaces: `Config.load(path)`, `FolderScope(paths)`, `Normalizer.normalize(raw, now)`, `FeatureWindow.add(event)`/`snapshot(now)`, `RuleDetector.evaluate(features, now)`.
- [x] Write behavior tests for invalid configuration, excluded paths, duplicates, boundary moves, window expiry, multi-signal alerts and cooldown escalation.
- [x] Run tests and observe missing implementation.
- [x] Implement dataclasses, validation, bounded monotonic windows and transparent rules.
- [x] Run `python -m unittest discover -s tests -v`; require green.

### Task 2: Live lifecycle and logs
Files: `monitor.py`, `local_log.py`; `tests/test_monitor.py`.
Interfaces: `Monitor.start(paths)`, `stop()`, `snapshot()`, `drain_messages()`, `JsonLog.write(record)`.
- [x] Write tests using real watchdog events in disposable directories plus injected I/O failures.
- [x] Observe failures, implement threaded lifecycle and rotating metadata logs.
- [x] Verify all event types, no file-content reads/writes, stop, restart and errors with the full suite.

### Task 3: Sandboxed demonstration
Files: `simulator.py`; `tests/test_simulator.py`.
Interfaces: `Sandbox.create(parent, name)`, `Sandbox.run(mode, cancel)`.
- [x] Write escape, existing-folder refusal, replacement, link and benign/burst integration tests.
- [x] Observe failures; implement exclusive flat-file simulator with Windows directory locks.
- [x] Run full suite; observe burst alert reasons from actual watchdog monitoring.

### Task 4: Tkinter app and release
Files: `ui.py`, `__main__.py`, `README.md`, config, packaging instructions, `tests/test_ui.py`, documentation.
- [x] Write Tk lifecycle/alert/error tests, observe failures, implement responsive UI and confirmation flow.
- [x] Run the documented setup/launch and test commands on Windows.
- [x] Review all source for scope, unsafe actions and false claims; obtain an independent final review.
- [x] Record exact environment, checks and limitations in `docs/validation.md`; deliver source archive.
