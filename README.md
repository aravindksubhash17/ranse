# RansomSense

**Early Ransomware Detection Using File Behavior Monitoring**

A local Windows student research prototype. It watches explicitly selected folders, counts file-system events over short windows, and displays explainable suspicious-activity alerts. **It does not prevent data loss or establish that ransomware is present.**

## Implemented

- Python/Tkinter interface with folder selection, Start/Stop, status, recent counts, timestamped alerts and a local-log control.
- Native Windows monitoring with `watchdog==7.1.1`: create, modify, rename and delete events; duplicate-event debounce.
- Direct files in each selected folder only. **Subfolders are not watched automatically**; add each subfolder explicitly. Up to 32 selected folders, no remembered or automatic selections.
- Metadata-only sliding-window features and configurable, multi-signal rules; medium/high levels have explicit definitions below.
- Local rotating JSONL event/alert logs. No runtime network calls, file-content scanning, encryption, process control, quarantine or other response actions.
- Confirmed, newly created `RansomSense-Test-…` folders for benign and burst demonstrations. The simulator touches only files it creates.
- Windows integration and safety tests; see [observed validation](docs/validation.md).

## Setup and launch (PowerShell)

Use **64-bit Python 3.12 with Tcl/Tk** from the official Windows Python installer. This build was tested on Python 3.12.10 / Tk 8.6 / Windows 11; other Python or Windows versions have not been validated here. Installation needs internet access for watchdog; normal operation is local and offline. No administrator privileges are required.

Extract the source archive, open PowerShell inside its `RansomeSense` folder, then run:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m ransomsense --config config.example.json
```

The direct interpreter paths avoid any need to change PowerShell's execution policy. If `python` is not on PATH, use the full path to your installed `python.exe` for the first command. If your Python launcher is configured, `py -3.12` is an alternative. `python -m tkinter` checks that Tcl/Tk is installed.

To use built-in defaults, omit `--config`. To change the log destination:

```powershell
.\.venv\Scripts\python.exe -m ransomsense --log-dir .\local-logs
```

Keep the log directory outside all monitored folders. Do not select the source directory itself while using the example log destination. `--help` lists the command-line options. [Packaging instructions](docs/packaging.md) describe an optional executable build; no executable is included or claimed tested.

## Safe demo

1. Launch the app and click **New Test Folder…**. Select a normal writable local parent, such as a dedicated folder under Documents.
2. Read and confirm the exact new `RansomSense-Test-<random>` path. Only this new child is created and added to the watched list; selecting its parent does not monitor that parent.
3. Click **Start Monitoring**. Check the folder list and **Monitoring** status.
4. Click **Run Benign Activity**. Two disposable files are created, appended to, renamed to `.md`, then deleted. The default thresholds should not alert on this small workload alone.
5. For a clean window, wait at least 10 seconds, or Stop and Start again. Click **Run Activity Burst**. Forty-eight disposable files are created, appended to, renamed to `.rsdemo`, then deleted. The default rules are expected to display a burst/rename/delete alert with reasons. `.rsdemo` is a demo suffix; **no encryption happens**.
6. Click **Open Local Log** to inspect the session's JSONL metadata in Notepad. Rotated segments, if any, are beside it as `.1`, `.2`, `.3`.
7. Click **Stop Monitoring**. This also requests demo cancellation. The app remains open for reviewing alerts. Closing the app waits for background work to stop.

The test directory remains after the run. Successful runs remove only the files created by that run. Cancellation or an I/O error can leave disposable files; inspect and remove the test folder yourself when finished. Existing test directories cannot be adopted after restarting the app: create a new one. A normal user file in the test directory is never intentionally modified. Do not use a folder that another program actively changes as a hostile test environment.

To demonstrate normal manual operations, select a separate disposable folder with **Add Folder…**, then create/edit/rename/delete your own test text files there using Explorer or an editor. Never use actual malware.

## Rules and configuration

Use **Load Config…** while stopped, or edit `config.example.json` before launch. Invalid types, unknown keys, non-finite numbers and out-of-range values are rejected. Missing keys take the defaults. There is no learned model or numerical confidence score.

| Setting | Default | Meaning |
|---|---:|---|
| `window_seconds` | 10 | Sliding interval, using monotonic time; 1–120 seconds |
| `debounce_seconds` | 0.25 | Suppress repeated identical events on the same path; 0–2 seconds |
| `min_events` | 60 | Minimum total events for the burst gate |
| `min_rate` | 6 | Events per full configured window second for the burst gate |
| `min_renames` | 12 | Rename signal threshold |
| `min_deletes` | 12 | Deletion signal threshold |
| `min_folders` | 3 | Number of distinct selected folder aliases affected |
| `min_unusual_extensions` | 8 | Renames whose suffix changes to a configured unusual suffix |
| `cooldown_seconds` | 15 | Suppress same/lower-level alerts until this interval expires; high escalation is immediate |
| `unusual_extensions` | `.locked`, `.encrypted`, `.crypt`, `.ransom`, `.rsdemo` | Case-insensitive demonstration suffix list; not evidence of encrypted content |

Integer thresholds accept 1–20,000, except `min_folders` which accepts 1–32. The event queue and window each have a 20,000-event cap. Configurations requiring `min_rate × window_seconds > 20,000` are rejected because their burst gate could never be reached. A burst requires **both** `total >= min_events` and `total / window_seconds >= min_rate`.

- **Medium:** burst **and** at least one of rename, delete or affected-folder thresholds.
- **High:** burst **and** rename threshold **and** either the unusual-extension threshold or deletion threshold.
- **No alert:** conditions do not match, or cooldown suppresses a repeated alert. **This is not a low-risk or safe verdict.**

Rates always divide by the whole configured window, including just after Start. Counts are events, not unique files: multiple actions on one file contribute multiple events. Ordinary backups, builds, synchronizers and bulk renames/deletes can trigger alerts. Tune with benign workloads; these thresholds have **no evaluated detection accuracy**. Changing thresholds can make the default simulator stop triggering alerts.

## Privacy, scope and limitations

- Detection never opens file bodies; no contents, entropy, hashes, usernames, process IDs or process attribution are collected. Metadata checks list directory entries and inspect file attributes/identities.
- Each session maps folders to `F1`, `F2`, … in the order shown by the UI. Logs contain UTC timestamps, aliases, **relative filenames**, event types, rename destinations inside scope, thresholds, counts and explanations. Names can be sensitive even without contents. Absolute watched paths appear in the UI, but are omitted from logs. Nothing is uploaded.
- Default log location: `%LOCALAPPDATA%\RansomSense\logs`. Each session gets a unique file, rotating at about 2 MB with three backups (about 8 MB per session). **Old sessions are retained until you manually delete them.** Log privacy depends on your Windows account permissions; logs are not encrypted or tamper-proof.
- Drive roots, network shares/mapped network drives, system installation folders, hidden/system folder ancestors, symbolic links and junctions are rejected. Visible files marked hidden/system or as reparse points are ignored when their metadata is available. Attributes of already deleted files cannot always be recovered.
- Watches are non-recursive. Cross-boundary moves may appear as creates/deletes; only within-scope destinations are logged. OS reporting can combine, omit or reorder events. A directory deletion may be reported as a file deletion by the Windows backend. File-attribution and byte-level changes cannot be inferred from this stream.
- Queue/window overflow, reported OS event loss, logger failure and observed watcher failure stop monitoring with an error. Native-reader health probing is scoped to the pinned watchdog 7.1.1 internals and must be revisited on upgrade. Failed shutdown retains worker ownership, blocks restart and permits a Stop retry. Not every possible OS event loss is detectable. Stop abandons queued-but-unprocessed events and records their count; it is not an audit-grade recorder.
- The UI keeps the last 100 alerts. Rules use captured event times so delayed processing does not erase a burst. Counters describe the most recently processed window while catching up, then expire against current time when idle; after stop they freeze as a final-window snapshot. Restart clears detection state and begins a new log.
- Simulator directory locks and exclusive file handles restrict its own operations. It is a controlled-demo feature, not a security boundary against administrators, malicious kernel code or all hostile filesystem races. Native link tests that the host could not permit are explicitly listed in validation.
- Not an antivirus replacement, background service, anti-tampering tool, rollback system or production security product. No reliability, latency, throughput or detection metric has been measured against real ransomware.

## Architecture and files

```mermaid
flowchart LR
    U[Explicit folder selection] --> V[Scope validation]
    V --> W[watchdog: direct-file watches]
    W --> Q[Bounded event queue]
    Q --> N[Normalize and debounce]
    N --> F[Sliding-window metadata features]
    F --> R[Explainable multi-signal rules]
    N --> L[Local rotating JSONL log]
    R --> L
    R --> T[Tkinter alerts and counts]
    S[Confirmed disposable-file simulator] --> W
    T --> C[Start / Stop lifecycle]
    C --> W
```

```text
ransomsense/
  __main__.py     CLI entry and configuration loading
  ui.py           Tkinter controls and main-thread UI updates
  folders.py      Selection validation and explicit folder scope
  monitor.py      Observer lifecycle, queue, worker and error reporting
  events.py       Metadata normalization and debounce
  features.py     Sliding-window counts, rates and extension changes
  detector.py     Rules, explanations, levels and alert cooldown
  local_log.py    Metadata-only rotating logs
  simulator.py    Confirmed sandbox and Windows handle-based demo operations
tests/           Unit, real filesystem, simulator and Tk lifecycle tests
docs/            Design, sample log, packaging and observed validation
config.example.json
requirements.txt
run_ransomsense.py
```

Run tests from the project folder:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Tests create only uniquely named temporary directories inside the checkout and remove their own test directories afterward. Tk tests require an interactive Windows desktop. Filesystem-specific tests report skips if Windows permissions prevent a fixture from being created. A skip is not a passed check.

## Troubleshooting

| Symptom | Action |
|---|---|
| Python not found | Use the full installed `python.exe` path or a configured `py -3.12`; do not change system security settings. |
| `No module named watchdog` | Install `requirements.txt` with the same virtual-environment interpreter used to launch. |
| Tkinter missing | Modify/repair your Python installation to include Tcl/Tk. |
| Folder rejected | Choose a normal visible local directory; do not use a drive root, AppData, Windows, Program Files, network share or junction. Add subfolders individually. |
| Access denied | Use a folder your normal Windows account can list; the app does not elevate privileges. |
| Test folder cannot be created | Choose a writable local parent. The simulator refuses existing names and fails if it cannot obtain its safety handles. |
| No alerts | Confirm Monitoring status, selected direct folder, current thresholds and a fresh window. No alert is not a safety guarantee. |
| Too many alerts | Review the reasons; normal bulk operations can match. Adjust the documented thresholds while stopped. |
| Logging failure / disk full | Free space or choose a writable log destination outside the watched scope, then restart monitoring. |
| Observer/event-loss error | Stop, reduce the workload or number of selected folders, and start a fresh session. The interrupted log is incomplete. |
| Demo fails midway | Stop monitoring, inspect the disposable test directory, and create a new test folder. Do not broaden permissions or use sensitive folders. |
| Log won't open | Read the displayed `.jsonl` path in a text editor; rotated segments are beside it. |

## Future work — not implemented

- A reproducible evaluation using documented, labeled benign/suspicious behavior data and precision, recall, F1 and false-positive rate.
- Optional ML only after documenting the dataset, labels, leakage prevention, train/test split and reproducible metrics. No dataset, model or claimed accuracy is included.
- Any future content-derived feature would require a new privacy/safety design; entropy is deliberately absent from this metadata-only version.
- More OS/filesystem coverage, performance evaluation, installer/signing and accessibility testing.

## Credits and provenance

**Team:** Abhijith PS, AnaduKrishna VS, Aravind KS, Cindrel Shajan  
**Mentor:** Nidha C Velayudhan  
**Repository:** https://github.com/aravindksubhash17/ranse.git

The original `RansomeSense` repository was inspected through GitHub on 2026-12-07 and was empty; this is a new source implementation. The requested publishing destination is now `aravindksubhash17/ranse`, also inspected as empty before publication. The original spelling `RansomeSense` is retained for the local source directory; the application title is **RansomSense** as requested.

Runtime dependency: [watchdog 7.1.1 on PyPI](https://pypi.org/project/watchdog/7.1.1/) (native Windows file events; Apache-2.0). Python/Tkinter, ctypes and unittest provide the remaining functionality. Native simulator safety uses Microsoft's [CreateFile sharing semantics](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-createfilew), [directory-relative native creation](https://learn.microsoft.com/en-us/windows/win32/api/winternl/nf-winternl-ntcreatefile) and [same-directory simple-name rename](https://learn.microsoft.com/en-us/windows-hardware/drivers/ddi/ntifs/ns-ntifs-_file_rename_information). The Windows API code is isolated and commented in `simulator.py`; it is more involved than ordinary pathlib operations to avoid reopening untrusted paths. These references describe APIs, not evidence of ransomware detection effectiveness.
