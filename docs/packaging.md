# Running and optional Windows packaging

The supported delivery here is source, launched with the README's Python commands. A frozen executable has **not** been built or tested in this delivery. Packaging does not improve detection accuracy or grant production readiness.

To attempt a Windows build, use a **separate** build environment on Windows with Python 3.12. The optional build tool is pinned independently from the runtime dependency:

```powershell
python -m venv .build-venv
.\.build-venv\Scripts\python.exe -m pip install -r requirements.txt "pyinstaller==6.22.3"
.\.build-venv\Scripts\python.exe -m PyInstaller --noconfirm --clean --windowed --onedir --name RansomSense run_ransomsense.py
.\dist\RansomSense\RansomSense.exe
```

`run_ransomsense.py` imports the application entry point normally so relative package imports work. Copy the whole `dist\RansomSense` directory when distributing; do not copy just the executable. Default configuration is built into the application. Distribute `config.example.json` separately if users want editable thresholds, then pass `--config` with its path or use Load Config.

Before distribution, actually test on a clean Windows account: launch, select one disposable folder, Start, benign demo, burst alert, Open Local Log, Stop, close and relaunch. Repeat the source tests, confirm all worker threads stop, and inspect the log for metadata only. Do not disable security software or bypass a system warning to run a build. Code signing and installer creation are future work.

PyInstaller is an optional packaging dependency, not required to run or test the source. [PyInstaller 6.22.3](https://pypi.org/project/pyinstaller/6.22.3/) was the release selected for these instructions; the build recipe remains unverified.
