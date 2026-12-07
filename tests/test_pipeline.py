import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from watchdog.events import FileCreatedEvent, FileDeletedEvent, FileModifiedEvent, FileMovedEvent

from ransomsense.config import Config
from ransomsense.detector import RuleDetector
from ransomsense.events import Normalizer
from ransomsense.features import FeatureWindow
from ransomsense.folders import FolderScope, SelectionError


class PipelineTests(unittest.TestCase):
    def setUp(self):
        # A visible workspace directory, not Windows' hidden AppData temp tree.
        self.temp = tempfile.TemporaryDirectory(dir=Path.cwd(), prefix="RansomSense-Test-")
        self.root = Path(self.temp.name)
        self.scope = FolderScope([self.root])
        self.config = Config()
        self.normalizer = Normalizer(self.scope, self.config)

    def tearDown(self):
        self.temp.cleanup()

    def test_configuration_rejects_typos_invalid_numbers_and_wrong_types(self):
        for data in ({"renmaes": 2}, {"window_seconds": 0}, {"min_events": True},
                     {"min_rate": float("nan")}, {"cooldown_seconds": -1},
                     {"unusual_extensions": "locked"}, {"min_events": 20001},
                     {"min_rate": 10**400}, {"min_folders": 33},
                     {"window_seconds": 120, "min_rate": 20000}):
            with self.subTest(data=data), self.assertRaises(ValueError):
                Config.from_dict(data)
        path = self.root / "config.json"
        path.write_text(json.dumps({"min_events": 20}), encoding="utf-8")
        self.assertEqual(Config.load(path).min_events, 20)

    def test_selection_rejects_roots_missing_hidden_and_overlapping_duplicates(self):
        hidden = self.root / ".hidden"
        hidden.mkdir()
        for paths in ([], [Path(self.root.anchor)], [self.root / "missing"], [hidden],
                      [self.root, self.root]):
            with self.subTest(paths=paths), self.assertRaises(SelectionError):
                FolderScope(paths)

    def test_inaccessible_folder_has_readable_error(self):
        with patch("ransomsense.folders.os.scandir", side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(SelectionError, "Cannot access"):
                FolderScope([self.root])

    def test_watch_scope_is_direct_children_and_never_sibling_or_hidden(self):
        subdir = self.root / "sub"
        subdir.mkdir()
        for p in (subdir / "x.txt", self.root.parent / "outside.txt", self.root / ".secret"):
            self.assertIsNone(self.normalizer.normalize(FileCreatedEvent(str(p)), 1))
        event = self.normalizer.normalize(FileCreatedEvent(str(self.root / "ok.txt")), 1)
        self.assertEqual((event.folder, event.path, event.kind), ("F1", "ok.txt", "create"))

    def test_debounce_preserves_different_events_and_recreate(self):
        p = str(self.root / "x.txt")
        self.assertIsNotNone(self.normalizer.normalize(FileModifiedEvent(p), 1))
        self.assertIsNone(self.normalizer.normalize(FileModifiedEvent(p), 1.1))
        self.assertIsNotNone(self.normalizer.normalize(FileModifiedEvent(p), 1.5))
        self.assertIsNotNone(self.normalizer.normalize(FileCreatedEvent(p), 1.6))
        self.assertIsNotNone(self.normalizer.normalize(FileDeletedEvent(p), 1.7))
        self.assertIsNotNone(self.normalizer.normalize(FileCreatedEvent(p), 1.8))

    def test_boundary_rename_hides_outside_path(self):
        event = self.normalizer.normalize(FileMovedEvent(str(self.root / "in.txt"),
                                                       str(self.root.parent / "private.txt")), 1)
        self.assertEqual(event.kind, "delete")
        self.assertIsNone(event.dest_path)
        self.assertNotIn("private", str(event))

    def test_window_counts_rates_folders_and_expires(self):
        other = self.root / "other"
        other.mkdir()
        norm = Normalizer(FolderScope([self.root, other]), self.config)
        window = FeatureWindow(self.config)
        for raw, now in [(FileCreatedEvent(str(self.root / "a.txt")), 1),
                         (FileMovedEvent(str(other / "b.txt"), str(other / "b.locked")), 2)]:
            window.add(norm.normalize(raw, now))
        features = window.snapshot(2)
        self.assertEqual((features.total, features.renames, features.folders,
                          features.unusual_extensions, features.rate), (2, 1, 2, 1, 0.2))
        self.assertEqual(window.snapshot(12).total, 0)

    def burst(self, kinds):
        window = FeatureWindow(self.config)
        normalizer = Normalizer(self.scope, self.config)
        for i, kind in enumerate(kinds):
            p = str(self.root / f"file{i}.txt")
            raw = (FileMovedEvent(p, p + ".locked") if kind == "rename" else
                   FileDeletedEvent(p) if kind == "delete" else FileModifiedEvent(p))
            window.add(normalizer.normalize(raw, 1 + i / 1000))
        return window.snapshot(2)

    def test_one_signal_alone_never_alerts(self):
        self.assertIsNone(RuleDetector(self.config).evaluate(self.burst(["modify"] * 100), 2))
        self.assertIsNone(RuleDetector(self.config).evaluate(self.burst(["rename"] * 10), 2))

    def test_burst_has_explainable_risk_and_cooldown_allows_escalation(self):
        detector = RuleDetector(self.config)
        medium = self.burst(["delete"] * 12 + ["modify"] * 48)
        alert = detector.evaluate(medium, 2)
        self.assertEqual(alert.level, "medium")
        self.assertGreaterEqual(len(alert.reasons), 2)
        self.assertIsNone(detector.evaluate(medium, 3))
        high = self.burst(["rename"] * 12 + ["modify"] * 48)
        self.assertEqual(detector.evaluate(high, 4).level, "high")


if __name__ == "__main__":
    unittest.main()
