import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from store import Store  # noqa: E402


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "state" / "board-state.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_file_not_initialized(self):
        s = Store(self.path)
        s.load()
        self.assertFalse(s.initialized)
        self.assertEqual(s.seen_failures, set())
        self.assertEqual(s.device, [])

    def test_seen_survives_reload(self):
        s = Store(self.path)
        s.load()
        s.seen_failures.add("gh:1")
        s.save()
        s2 = Store(self.path)
        s2.load()
        self.assertIn("gh:1", s2.seen_failures)
        self.assertTrue(s2.initialized)

    def test_corrupt_file_starts_clean(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("{not json")
        s = Store(self.path)
        s.load()
        self.assertEqual(s.seen_failures, set())
        self.assertEqual(s.device, [])

    def test_device_sampling_and_window(self):
        s = Store(self.path)
        s.load()
        for t in (0, 100, 400):
            s.add_device_sample(t, 30.0, 80)
        self.assertEqual([x["t"] for x in s.device], [0, 400])
        s.add_device_sample(90000, 31.0, 79)
        self.assertEqual([x["t"] for x in s.device], [90000])

    def test_seen_capped(self):
        s = Store(self.path)
        s.load()
        s.seen_failures.update(f"k{i:04d}" for i in range(600))
        s.save()
        data = json.loads(self.path.read_text())
        self.assertEqual(len(data["seen_failures"]), 500)


if __name__ == "__main__":
    unittest.main()
