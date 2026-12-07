# RansomSense design

## Intent and scope
Implement the supplied student-project specification as a local Windows Python/Tkinter application. The upstream repository was inspected on 2026-12-07: GitHub reports size 0 and an empty contents collection; there is no README, configuration, or project instruction to preserve. No dataset was supplied.

Only explicitly selected directories are watched. Watches are deliberately **non-recursive**: add each subfolder separately. Reject drive roots, UNC paths, hidden/system directories and reparse points, including ancestors. This is an implementation choice to enforce the requested scope without recursive OS subscriptions to excluded directories. No automatic startup or persisted selections.

## Approach
Use watchdog's native Windows observer, Tkinter from Python, standard-library JSON configuration and unittest. A web UI would add a server and dependency burden; polling would lose short-lived operations. A trained model is excluded because there is no labeled dataset. Metadata-only rules require no file-content reads; entropy is omitted.

`ransomsense/` contains `__main__.py`/`ui.py`, `folders.py`/`monitor.py`, `events.py`, `features.py`, `detector.py`, `local_log.py`, `simulator.py`, and `config.py`. Tests exercise safety boundaries, rules, actual watchdog events and the Tk UI. Documentation covers configuration, architecture, safe demo, privacy and validation.

## Flow and threading
The observer sends timestamped events to a bounded queue. One analysis worker normalizes and debounces events, computes an incrementally maintained monotonic sliding window on the observed event timeline, evaluates multi-signal rules, writes rotating JSONL metadata logs, and publishes bounded UI messages. Once caught up, idle snapshots expire against current time. Tk polls messages and statistics on its main thread. Start/stop and the simulator run outside Tk's event loop. Stop joins the observer and worker; no work is collected after successful completion. Failed shutdown keeps ownership of outstanding threads, blocks restart and permits retry. Health checks include watchdog 7.1.1's native Windows reader. Event loss or a logging/observer failure is visible instead of presenting an incomplete stream as healthy.

## Rules and privacy
Default 10-second window, 60 events and 6 events/second burst gate. A medium alert also requires 12 renames, 12 deletions, or 3 affected directories. High additionally requires 12 renames and 8 unusual extension changes, or both 12 renames and 12 deletions. Extension changes alone never alert. No-alert is not a safety judgment; do not display a reassuring low-risk verdict. Cooldown is 15 seconds, with immediate escalation from medium to high. Thresholds are demonstration defaults, not evaluated accuracy claims.

Logs store UTC times, per-session folder aliases, relative filenames, event kinds, feature counts and alert reasons; filenames may still be sensitive. They do not contain file bodies, full watched paths, usernames, process attribution or network telemetry. Logs default to the user's local application data and rotate at 2 MB with 3 backups. The log location cannot be a monitored folder.

## Simulator boundary
The UI asks for a parent and confirms the exact new `RansomSense-Test-<random>` child. A native directory-relative create returns a pinned handle atomically; an existing folder is never adopted. A live in-memory sandbox object owns the new directory identity. The simulator exclusively creates unpredictable direct-child disposable files relative to that directory's handle, modifies the same open file handles, uses native same-directory simple-name renames and marks only those handles for deletion. On Windows, read-shared directory handles pin the entire ancestor chain against write/rename/delete while it runs, and reparse points are rejected. The native same-directory rename avoids the destination-directory reopen required by Win32 absolute-path rename, allowing strict directory pinning to remain in force. It does not recursively clean up or touch pre-existing files. Benign and burst modes operate in this sandbox only. The demonstration is not a hostile-process security boundary.

## Verification and exclusions
Use real benign operations in disposable directories, unit safety/rule tests, and UI lifecycle tests. Verify no monitor writes to watched files, metadata-only logging, burst explanations, ordinary events, stop, invalid/inaccessible selections, queue limits and simulator escape attempts. No ransomware, encryption, process control, quarantine, uploads, fabricated metrics, or bundled ML. A source release is required; an executable build is optional and must be labeled unverified unless actually built.
