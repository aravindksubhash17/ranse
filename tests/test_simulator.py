import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from ransomsense.config import Config
from ransomsense.monitor import Monitor
from ransomsense.simulator import Sandbox, SandboxError, PinnedDirectory, _open_handle
from test_monitor import wait_for


class SimulatorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="RansomSense-Test-")
        self.base = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def test_rejects_existing_folder_and_traversal_names(self):
        sandbox = Sandbox.create(self.base, Sandbox.new_name())
        for name in (sandbox.path.name, "../outside", "ordinary", "RansomSense-Test-123456789abc/child"):
            with self.subTest(name=name), self.assertRaises((SandboxError, FileExistsError)):
                Sandbox.create(self.base, name)

    def test_benign_run_does_not_touch_unowned_files_or_outside_sentinel(self):
        sentinel = self.base / "outside.txt"
        sentinel.write_bytes(b"outside sentinel")
        sandbox = Sandbox.create(self.base, Sandbox.new_name())
        unowned = sandbox.path / "user-file.txt"
        unowned.write_bytes(b"unowned sentinel")
        result = sandbox.run("benign")
        self.assertEqual((result["created"], result["modified"], result["renamed"], result["deleted"]), (2, 2, 2, 2))
        self.assertEqual(sentinel.read_bytes(), b"outside sentinel")
        self.assertEqual(unowned.read_bytes(), b"unowned sentinel")
        self.assertEqual(list(sandbox.path.iterdir()), [unowned])

    def test_replaced_sandbox_is_rejected(self):
        sandbox = Sandbox.create(self.base, Sandbox.new_name())
        sandbox.path.rename(self.base / "original")
        sandbox.path.mkdir()
        with self.assertRaisesRegex(SandboxError, "replaced"):
            sandbox.run("burst")
        self.assertEqual(list(sandbox.path.iterdir()), [])

    def test_new_directory_is_pinned_before_its_identity_is_recorded(self):
        name = Sandbox.new_name()
        target = self.base / name
        original = Path.stat

        def attempt_replacement(path, *args, **kwargs):
            if path == target:
                with self.assertRaises(OSError):
                    path.rename(self.base / "replacement-attempt")
            return original(path, *args, **kwargs)

        with patch.object(Path, "stat", attempt_replacement):
            sandbox = Sandbox.create(self.base, name)
        self.assertEqual(sandbox.path, target)

    def test_windows_directory_pin_prevents_ancestor_relocation(self):
        sandbox = Sandbox.create(self.base, Sandbox.new_name())
        with PinnedDirectory(sandbox.path):
            with self.assertRaises(OSError):
                sandbox.path.rename(self.base / "escaped")
            with self.assertRaises(OSError):
                self.base.rename(self.base.with_name(self.base.name + "-moved"))

    def test_all_directory_pins_deny_new_writable_handles(self):
        sandbox = Sandbox.create(self.base, Sandbox.new_name())
        with PinnedDirectory(sandbox.path) as pin:
            for path in (self.base, sandbox.path):
                try:
                    handle = _open_handle(pin.api, path, 0x2, 0x7, 3, 0x02000000)
                except OSError as exc:
                    self.assertEqual(exc.winerror, 32)
                else:
                    pin.api.CloseHandle(handle)
                    self.fail("A writable directory handle could change the pinned directory's reparse state")

    def test_hard_link_to_outside_is_never_touched(self):
        sandbox = Sandbox.create(self.base, Sandbox.new_name())
        sentinel = self.base / "outside.txt"
        sentinel.write_bytes(b"must survive")
        try:
            os.link(sentinel, sandbox.path / "unowned-hardlink.txt")
        except OSError as exc:
            self.skipTest(f"Host does not allow creating hard links: {exc}")
        sandbox.run("burst")
        self.assertEqual(sentinel.read_bytes(), b"must survive")

    def test_cancellation_and_invalid_mode_do_not_write(self):
        sandbox = Sandbox.create(self.base, Sandbox.new_name())
        with self.assertRaises(ValueError):
            sandbox.run("destructive")
        cancel = threading.Event()
        cancel.set()
        self.assertEqual(sandbox.run("burst", cancel)["created"], 0)
        self.assertEqual(list(sandbox.path.iterdir()), [])

    def test_actual_burst_produces_explained_alert(self):
        sandbox = Sandbox.create(self.base, Sandbox.new_name())
        monitor = Monitor(Config(), self.base / "logs")
        try:
            monitor.start([sandbox.path])
            sandbox.run("burst")
            wait_for(lambda: monitor.snapshot()["alerts"] > 0)
            alerts = [x for x in monitor.drain_messages() if x["type"] == "alert"]
            self.assertTrue(alerts)
            self.assertTrue(any(x["level"] == "high" for x in alerts))
            self.assertTrue(any("renames" in reason for x in alerts for reason in x["reasons"]))
        finally:
            monitor.stop()


if __name__ == "__main__":
    unittest.main()
