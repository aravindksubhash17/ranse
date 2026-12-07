# Observed validation — 2026-12-07

This is a record of checks actually run, not a ransomware detection evaluation.

## Environment and final results

- Windows 11, reported build `10.0.26300` (AMD64).
- CPython **3.12.10**, Tk **8.6**, watchdog **7.1.1**.
- Final full suite: **36 tests run, 35 passed, 1 skipped, 0 failures/errors**, in **22.394 seconds** on this host. Runtime is a test-run observation, not an application performance claim.
- The skipped test is `test_hard_link_to_outside_is_never_touched`: Windows denied `os.link` fixture creation with **WinError 5 (Access is denied)**. The intended hard-link scenario was therefore **not verified**. No permissions were weakened to run it.
- `python -m pip check`: **No broken requirements found.**
- `python -m compileall -q ransomsense tests`: exit 0.
- `git diff --check`: no whitespace errors (Git printed its ordinary Windows LF/CRLF conversion notices).

The exact documented setup was run from the checkout:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

The CLI `python -m ransomsense --help` returned its options successfully. The actual app was launched with the example configuration and its desktop window visually inspected. Real Tk tests exercised controls and alert text; they are not merely UI mocks. A fresh project-local virtual environment was used for the final suite; earlier development used a separate virtual environment in `work/`.

## Checks and observations

| Requirement / boundary | How checked | Observed result |
|---|---|---|
| Ordinary create/modify/rename/delete | Real benign operations in a disposable visible local directory; waited for each feature count; parsed the real JSONL log | All four event kinds recorded |
| Explainable burst alert | Real sandbox burst and real watchdog observer with defaults | At least one high-level alert, with multiple reasons including renames |
| Single signal is not proof | Unit fixtures: high modify counts alone and small rename counts | No alert |
| Window, rates and breadth | Hand-derived event fixtures and expiry boundary checks | Expected counts, folders and full-window rate; old events expire |
| Debounce | Repeated modify events plus create/delete/recreate | Duplicate modify suppressed; distinct actions preserved |
| Risk escalation | Qualifying medium window followed by high window inside cooldown | Repeated medium suppressed; high escalation emitted |
| Stop and restart | Stopped real watcher, created another file, compared unchanged log, then restarted | No further logging after completed Stop; new session starts with empty counters |
| Monitoring does not edit existing contents | Existing sentinel bytes and modification time compared before/after; guarded Python content-open calls during monitor-only interval | Sentinel unchanged; guarded content opens not attempted |
| Metadata-only logs | Parsed generated JSONL and checked for distinctive test contents and absolute watched root | Neither test contents nor absolute watched root appeared |
| Invalid selection | Missing folder, drive root, dot-hidden folder, no selection, duplicate selection | Readable rejection |
| Inaccessible selection | Injected PermissionError from the directory-listing OS boundary | Readable `Cannot access` error; actual account ACLs were not modified |
| Direct-folder scope | Outside sibling, unselected nested folder, hidden file and boundary rename fixtures | Excluded events dropped; outside rename destination not recorded |
| Log scope | UNC/device log inputs, overlapping watch/log path, injected reparse metadata | Rejected before log writes; actual junction creation not exercised |
| Local log rotation | Small rotation limit and multiple metadata records | Three parseable segments with two configured backups |
| Log failure | Injected disk-write OSError into active real monitor | Failed state and readable error; no silent healthy status |
| Queue overflow | Saturated collector queue, real monitor failure path | Visible overflow failure |
| Removed selected folder | Removed the empty watched test directory | Visible monitoring failure |
| Dead native reader | Real observer/emitter; injected dead-reader state at the native-thread health boundary | Visible native-reader failure despite live emitter |
| Failed shutdown | Stubbed still-live observer; separate injected driver cleanup exception | Restart blocked, error visible, ownership retained and Stop retry supported |
| Delayed analysis | Timestamped qualifying events placed into the live worker queue with capture times 30 seconds old | Burst still alerted on observed-time window; idle counters then expired |
| Invalid configuration | Unknown keys, booleans, nonfinite/huge numbers, impossible burst rate/window combination, excessive folder threshold | ValueError instead of silent acceptance or OverflowError |
| Simulator containment | Existing-folder/traversal rejection, replaced folder, outside sentinel, unowned file inside sandbox | Refused invalid targets; unrelated files unchanged |
| Simulator creation race boundary | Attempted directory replacement at the identity-capture boundary | New directory already pinned, replacement refused |
| Simulator directory locks | Tried renaming the sandbox/ancestor and acquiring writable directory handles while pinned | Windows refused those operations |
| Simulator cancellation | Pre-set cancellation and invalid mode | No disposable files written |
| UI lifecycle | Actual Tk buttons and real monitor/simulator; timer callback during burst | Status/control transitions and high alert text observed; Tk callback ran during demo |
| Confirmation refusal | Declined the new-test-folder dialog through its test boundary | No directory created or selected |
| Close during startup | Initiated Start then Close | Window destroyed only after monitoring stopped |
| Failed-driver UI | Injected outstanding driver state | Start/Load Config disabled, Stop still available; failed session cannot be discarded |

## Review and corrections

An independent read-only code review examined the implementation against the user's specification. Its findings led to regression tests and corrections for local log destinations, native-reader health, retained ownership during failed shutdown, delayed-window evaluation, feasible configuration validation and simulator directory identity. Incremental feature counters replace whole-window rescans per event.

Simulator creation now atomically returns a handle from a new directory-relative create. All ancestor and sandbox directory handles exclude write/delete sharing during runs. Disposable files are created relative to that directory handle; modification, same-directory rename and deletion use the same exclusive file handle. The final same-directory native rename was verified with these stricter directory locks in place. Full hostile-process or kernel-level race resistance has **not** been evaluated.

## Not verified / future work

- Native hard-link fixture (permission-denied skip) and real junction/symlink manipulation.
- Actual ACL-denied directory selection and actual disk-full/native-driver fault injection: those failures were exercised through controlled OS-boundary substitutes.
- A clean second PC, other Windows builds, other Python versions, non-NTFS volumes, high-DPI/accessibility variants, long-running endurance and throughput limits.
- Frozen executable, installer, signing and distribution. Packaging instructions are provided but not claimed tested.
- Precision, recall, F1, false-positive rate, production reliability, prevention of data loss or behavior against real ransomware. No malware was used, and no dataset or ML model exists in this version.

The source was developed and validated locally on `codex/ransomsense`. The subsequently requested publishing destination is `https://github.com/aravindksubhash17/ranse.git`, on `main`. Publishing does not change the validation scope or establish any additional detection results.
