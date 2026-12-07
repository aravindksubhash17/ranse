import tempfile
import time
import tkinter as tk
import unittest
from pathlib import Path
from unittest.mock import patch

from ransomsense.config import Config
from ransomsense.simulator import Sandbox
from ransomsense.ui import Application


class UITests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="RansomSense-Test-")
        self.base = Path(self.temp.name)
        self.root = tk.Tk()
        self.root.withdraw()
        self.app = Application(self.root, Config(), self.base / "logs")

    def tearDown(self):
        self.app.sim_cancel.set()
        self.app.monitor.stop()
        if self.root.tk.call("info", "commands", "."):
            for callback in self.root.tk.call("after", "info"):
                self.root.after_cancel(callback)
            self.root.destroy()
        self.temp.cleanup()

    def until(self, predicate, timeout=8):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            self.root.update()
            if predicate():
                return
            time.sleep(0.02)
        self.fail("UI did not reach the expected state")

    def test_controls_run_real_monitor_and_render_alert_without_blocking_tk(self):
        sandbox = Sandbox.create(self.base, Sandbox.new_name())
        self.app.add_folder(sandbox.path)
        self.app.start_button.invoke()
        self.until(lambda: self.app.status_var.get() == "Monitoring")
        self.assertTrue(self.app.start_button.instate(["disabled"]))
        self.app.sandbox = sandbox
        self.app.run_simulator("burst")
        ticks = []
        self.root.after(50, lambda: ticks.append(True))
        self.until(lambda: "HIGH" in self.app.alert_text.get("1.0", "end"))
        self.assertTrue(ticks, "Tk callbacks must execute while the simulator runs")
        self.assertIn("renames", self.app.alert_text.get("1.0", "end"))
        self.app.stop_button.invoke()
        self.until(lambda: self.app.status_var.get() == "Stopped")
        self.until(lambda: not self.app.sim_busy)
        self.assertFalse(self.app.start_button.instate(["disabled"]))

    def test_empty_selection_displays_readable_error(self):
        with patch("ransomsense.ui.messagebox.showerror"):
            self.app.start_monitoring()
            self.until(lambda: bool(self.app.error_var.get()))
        self.assertIn("Select", self.app.error_var.get())

    def test_declining_sandbox_confirmation_creates_nothing(self):
        before = set(self.base.iterdir())
        with patch("ransomsense.ui.filedialog.askdirectory", return_value=str(self.base)), \
             patch("ransomsense.ui.messagebox.askyesno", return_value=False):
            self.app.new_sandbox()
        self.assertEqual(set(self.base.iterdir()), before)
        self.assertIsNone(self.app.sandbox)

    def test_close_during_start_waits_for_monitor_to_stop(self):
        folder = self.base / "watched"
        folder.mkdir()
        self.app.add_folder(folder)
        self.app.start_monitoring()
        self.app.close()
        self.until(lambda: not self.root.tk.call("info", "commands", "."))
        self.assertEqual(self.app.monitor.snapshot()["status"], "stopped")

    def test_failed_session_with_live_driver_cannot_be_discarded_by_loading_config(self):
        self.app.monitor._status = "failed"
        with patch.object(self.app.monitor, "_live_observer_threads", return_value=[object()]):
            self.app._buttons()
            self.assertTrue(self.app.config_button.instate(["disabled"]))
            self.assertTrue(self.app.start_button.instate(["disabled"]))
            self.assertFalse(self.app.stop_button.instate(["disabled"]))


if __name__ == "__main__":
    unittest.main()
