"""Tkinter view. All widget updates stay on the main thread."""

import os
import queue
import subprocess
import threading
import tkinter as tk
from collections import deque
from pathlib import Path
from tkinter import filedialog, messagebox, scrolledtext, ttk

from .config import Config
from .folders import FolderScope
from .monitor import Monitor
from .simulator import Sandbox


class Application:
    def __init__(self, root, config=None, log_dir=None, config_name="Built-in demonstration defaults"):
        self.root = root
        self.config = config or Config()
        self.monitor = Monitor(self.config, log_dir)
        self.folders = []
        self.sandbox = None
        self.sim_cancel = threading.Event()
        self.sim_busy = self.busy = self.closing = False
        self.jobs = queue.Queue()
        self.alerts = deque(maxlen=100)
        self.status_var = tk.StringVar(value="Stopped")
        self.error_var = tk.StringVar()
        self.count_var = tk.StringVar(value="No activity collected")
        self.sim_var = tk.StringVar(value="Create a disposable test folder to run a safe demonstration.")
        self.config_var = tk.StringVar(value=config_name)
        self.log_var = tk.StringVar(value=f"Logs: {self.monitor.log_dir}")
        self._build()
        self.root.protocol("WM_DELETE_WINDOW", self.close)
        self.root.after(100, self._poll)

    def _build(self):
        self.root.title("RansomSense | File Behavior Monitor")
        self.root.geometry("1080x820")
        self.root.minsize(820, 720)
        self.root.configure(bg="#f2f5f4")
        style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure("TFrame", background="#f2f5f4")
        style.configure("TLabel", background="#f2f5f4", foreground="#203c36", font=("Segoe UI", 10))
        style.configure("TButton", font=("Segoe UI", 10), padding=(12, 7))
        style.configure("Title.TLabel", font=("Segoe UI Semibold", 26))
        style.configure("Section.TLabel", font=("Segoe UI Semibold", 11))
        style.configure("Status.TLabel", font=("Segoe UI Semibold", 12), foreground="#176a55")
        style.configure("Treeview", rowheight=27, font=("Segoe UI", 10))
        style.configure("Accent.TButton", background="#176a55", foreground="white")
        style.map("Accent.TButton", background=[("disabled", "#c1ceca"), ("active", "#115443")])

        page = ttk.Frame(self.root, padding=24)
        page.pack(fill="both", expand=True)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(8, weight=1)
        heading = ttk.Frame(page)
        heading.grid(row=0, column=0, sticky="ew")
        ttk.Label(heading, text="RansomSense", style="Title.TLabel").pack(side="left")
        ttk.Label(heading, textvariable=self.status_var, style="Status.TLabel").pack(side="right")
        ttk.Label(page, text="Early ransomware detection using file behavior monitoring", font=("Segoe UI", 11)).grid(
            row=1, column=0, sticky="w", pady=(0, 8))
        notice = tk.Label(page, text="RESEARCH PROTOTYPE  •  Alerts and logs only. Not guaranteed to prevent data loss.",
                          background="#fff0ce", foreground="#694b16", anchor="w", padx=12, pady=9,
                          font=("Segoe UI", 10))
        notice.grid(row=2, column=0, sticky="ew", pady=(0, 12))

        scope = ttk.Frame(page)
        scope.grid(row=3, column=0, sticky="ew")
        ttk.Label(scope, text="01  WATCHED FOLDERS", style="Section.TLabel").pack(side="left")
        self.remove_button = ttk.Button(scope, text="Remove", command=self.remove_folder)
        self.remove_button.pack(side="right")
        self.add_button = ttk.Button(scope, text="Add Folder…", command=self.choose_folder)
        self.add_button.pack(side="right", padx=6)
        self.folder_tree = ttk.Treeview(page, columns=("alias", "path"), show="headings", height=3,
                                       selectmode="browse")
        self.folder_tree.heading("alias", text="Log alias")
        self.folder_tree.heading("path", text="Selected local folder — direct files only; subfolders are not watched")
        self.folder_tree.column("alias", width=85, stretch=False)
        self.folder_tree.column("path", width=600)
        self.folder_tree.grid(row=4, column=0, sticky="ew", pady=(6, 8))

        controls = ttk.Frame(page)
        controls.grid(row=5, column=0, sticky="ew")
        self.start_button = ttk.Button(controls, text="Start Monitoring", style="Accent.TButton",
                                       command=self.start_monitoring)
        self.start_button.pack(side="left")
        self.stop_button = ttk.Button(controls, text="Stop Monitoring", command=self.stop_monitoring)
        self.stop_button.pack(side="left", padx=6)
        ttk.Button(controls, text="Open Local Log", command=self.open_log).pack(side="right")
        self.config_button = ttk.Button(controls, text="Load Config…", command=self.load_config)
        self.config_button.pack(side="right", padx=6)

        stats = ttk.Frame(page, padding=(0, 12))
        stats.grid(row=6, column=0, sticky="ew")
        ttk.Label(stats, text="02  RECENT ACTIVITY", style="Section.TLabel").pack(anchor="w")
        ttk.Label(stats, textvariable=self.count_var, font=("Segoe UI", 11)).pack(anchor="w", pady=(5, 0))
        ttk.Label(stats, textvariable=self.config_var, foreground="#62766f").pack(anchor="w", pady=(4, 0))
        ttk.Label(page, text="03  ALERTS  ·  Suspicious behavior is not proof of ransomware", style="Section.TLabel").grid(
            row=7, column=0, sticky="w", pady=(0, 6))
        self.alert_text = scrolledtext.ScrolledText(page, height=8, wrap="word", font=("Segoe UI", 10),
                                                  bg="white", fg="#203c36", relief="flat", padx=12, pady=10)
        self.alert_text.grid(row=8, column=0, sticky="nsew")
        self.alert_text.tag_configure("high", foreground="#a42f30", font=("Segoe UI Semibold", 10))
        self.alert_text.tag_configure("medium", foreground="#91630b", font=("Segoe UI Semibold", 10))
        self._render_alerts()

        demo = ttk.Frame(page, padding=(0, 12, 0, 0))
        demo.grid(row=9, column=0, sticky="ew")
        ttk.Label(demo, text="04  SAFE DEMONSTRATION", style="Section.TLabel").pack(anchor="w")
        buttons = ttk.Frame(demo)
        buttons.pack(fill="x", pady=6)
        self.new_button = ttk.Button(buttons, text="New Test Folder…", command=self.new_sandbox)
        self.new_button.pack(side="left")
        self.benign_button = ttk.Button(buttons, text="Run Benign Activity", command=lambda: self.run_simulator("benign"))
        self.benign_button.pack(side="left", padx=6)
        self.burst_button = ttk.Button(buttons, text="Run Activity Burst", command=lambda: self.run_simulator("burst"))
        self.burst_button.pack(side="left")
        self.cancel_button = ttk.Button(buttons, text="Cancel Demo", command=self.sim_cancel.set)
        self.cancel_button.pack(side="right")
        ttk.Label(demo, textvariable=self.sim_var, wraplength=980).pack(anchor="w")
        ttk.Label(page, textvariable=self.error_var, foreground="#a42f30", wraplength=980).grid(
            row=10, column=0, sticky="w", pady=(8, 0))
        ttk.Label(page, textvariable=self.log_var, foreground="#62766f", wraplength=980).grid(
            row=11, column=0, sticky="w", pady=(6, 0))
        ttk.Label(page, text="Local metadata only: timestamps, folder aliases, filenames, counts and alert reasons.",
                  foreground="#62766f").grid(row=12, column=0, sticky="w")
        self._buttons()

    def _buttons(self):
        snapshot = self.monitor.snapshot()
        running = snapshot["status"] in ("monitoring", "stopping")
        idle = not (snapshot["active"] or running or self.busy or self.sim_busy or self.closing)
        for button in (self.add_button, self.remove_button, self.config_button, self.new_button, self.start_button):
            button.state(["!disabled" if idle else "disabled"])
        needs_stop = snapshot["active"] or running or snapshot["status"] == "failed"
        self.stop_button.state(["!disabled" if needs_stop and not self.busy and not self.closing else "disabled"])
        can_demo = running and self.sandbox and self.sandbox.path in self.folders and not (
            self.sim_busy or self.busy or self.closing)
        for button in (self.benign_button, self.burst_button):
            button.state(["!disabled" if can_demo else "disabled"])
        self.cancel_button.state(["!disabled" if self.sim_busy else "disabled"])

    def _error(self, error):
        self.error_var.set(str(error))
        messagebox.showerror("RansomSense", str(error), parent=self.root)

    def add_folder(self, path):
        if self.busy or self.monitor.snapshot()["status"] in ("monitoring", "stopping"):
            raise ValueError("Stop monitoring before changing folders.")
        scope = FolderScope([*self.folders, Path(path)])
        self.folders = list(scope.roots)
        self._render_folders()

    def _render_folders(self):
        self.folder_tree.delete(*self.folder_tree.get_children())
        for index, folder in enumerate(self.folders):
            self.folder_tree.insert("", "end", iid=str(index), values=(f"F{index + 1}", str(folder)))

    def choose_folder(self):
        path = filedialog.askdirectory(title="Select a folder — direct files only", parent=self.root, mustexist=True)
        if path:
            try:
                self.add_folder(path)
            except (ValueError, OSError) as exc:
                self._error(exc)

    def remove_folder(self):
        selected = self.folder_tree.selection()
        if selected:
            self.folders.pop(int(selected[0]))
            self._render_folders()

    def _submit(self, kind, action):
        self.busy = True
        self._buttons()

        def run():
            try:
                self.jobs.put((kind, action(), None))
            except Exception as exc:
                self.jobs.put((kind, None, str(exc)))

        threading.Thread(target=run, name=f"RansomSense-{kind}", daemon=True).start()

    def start_monitoring(self):
        if self.busy:
            return
        self.error_var.set("")
        self.status_var.set("Starting…")
        paths = tuple(self.folders)
        self._submit("start", lambda: self.monitor.start(paths))

    def stop_monitoring(self):
        if self.busy:
            return
        self.sim_cancel.set()
        self.status_var.set("Stopping…")
        self._submit("stop", self.monitor.stop)

    def load_config(self):
        path = filedialog.askopenfilename(parent=self.root, title="Load RansomSense configuration",
                                          filetypes=[("JSON configuration", "*.json")])
        if path:
            try:
                config = Config.load(path)
                self.config = config
                self.monitor = Monitor(config, self.monitor.log_dir)
                self.config_var.set(f"Config: {Path(path).name}  |  {config.window_seconds:g}s window")
            except ValueError as exc:
                self._error(exc)

    def new_sandbox(self):
        parent = filedialog.askdirectory(parent=self.root, title="Choose where to create a disposable test folder",
                                         mustexist=True)
        if not parent:
            return
        name = Sandbox.new_name()
        target = Path(parent) / name
        if messagebox.askyesno("Confirm disposable test folder",
                               f"Create and add this NEW folder to the watched list?\n\n{target}\n\n"
                               "The simulator will create, append to, rename and delete only its own disposable files "
                               "inside this folder. Existing files are never adopted. No encryption or malware.",
                               parent=self.root):
            self._submit("sandbox", lambda: Sandbox.create(parent, name))

    def run_simulator(self, mode):
        if self.sim_busy or not self.sandbox:
            return
        if self.monitor.snapshot()["status"] != "monitoring" or self.sandbox.path not in self.folders:
            self._error("Add the test folder and start monitoring before running a demonstration.")
            return
        self.sim_busy = True
        self.sim_cancel.clear()
        self.sim_var.set(f"Running {mode} activity in {self.sandbox.path}")
        self._buttons()

        def run():
            try:
                self.jobs.put(("simulation", self.sandbox.run(mode, self.sim_cancel), None))
            except Exception as exc:
                self.jobs.put(("simulation", None, str(exc)))

        threading.Thread(target=run, name="RansomSense-simulator", daemon=True).start()

    def open_log(self):
        path = self.monitor.log_path
        if path is None or not path.exists():
            self._error("No local log yet. Start monitoring to create one.")
            return
        try:
            editor = Path(os.environ.get("WINDIR", r"C:\Windows")) / "System32" / "notepad.exe"
            subprocess.Popen([str(editor), str(path)])
        except OSError as exc:
            self._error(f"Cannot open the log: {exc}")

    def _render_alerts(self):
        self.alert_text.configure(state="normal")
        self.alert_text.delete("1.0", "end")
        if not self.alerts:
            self.alert_text.insert("end", "No alerts in this session. This does not mean files are safe.\n")
        for alert in reversed(self.alerts):
            self.alert_text.insert("end", f"{alert['timestamp']}  |  {alert['level'].upper()}\n", alert["level"])
            self.alert_text.insert("end", "\n".join("• " + reason for reason in alert["reasons"]) + "\n\n")
        self.alert_text.configure(state="disabled")

    def _poll(self):
        while not self.jobs.empty():
            kind, result, error = self.jobs.get_nowait()
            if kind == "simulation":
                self.sim_busy = False
                self.sim_var.set("Demo stopped with an error." if error else
                                 f"Demo {'cancelled' if result['cancelled'] else 'finished'}: "
                                 f"{result['created']} created, {result['modified']} modified, "
                                 f"{result['renamed']} renamed, {result['deleted']} deleted.")
            else:
                self.busy = False
            if error:
                self.closing = False
                self._error(error)
            elif kind == "sandbox":
                self.sandbox = result
                try:
                    self.add_folder(result.path)
                    self.sim_var.set(f"Test folder ready: {result.path}\nStart Monitoring, then choose a demo.")
                except ValueError as exc:
                    self._error(exc)
            elif kind == "start":
                self.alerts.clear()
                self._render_alerts()
            elif kind == "close":
                self.root.destroy()
                return
        for message in self.monitor.drain_messages():
            if message["type"] == "alert":
                self.alerts.append(message)
                self._render_alerts()
                self.root.bell()
            elif message["type"] == "error":
                self.sim_cancel.set()
                self._error(message["message"])
        snapshot = self.monitor.snapshot()
        if not self.busy:
            self.status_var.set(snapshot["status"].title())
        f = snapshot["features"]
        prefix = "Final window" if snapshot["status"] != "monitoring" else "Last"
        self.count_var.set(f"{prefix} {f.window_seconds:g}s:  {f.total} events  ·  {f.rate:.1f}/s  |  "
                           f"Create {f.creates}  Modify {f.modifies}  Rename {f.renames}  Delete {f.deletes}  |  "
                           f"Folders {f.folders}")
        self.log_var.set(f"Log: {self.monitor.log_path or self.monitor.log_dir}")
        self._buttons()
        if self.closing and not self.busy and not self.sim_busy:
            self._submit("close", self.monitor.stop)
        self.root.after(100, self._poll)

    def close(self):
        self.closing = True
        self.sim_cancel.set()
        self._buttons()
