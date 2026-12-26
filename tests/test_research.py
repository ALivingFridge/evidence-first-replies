import json
from pathlib import Path
import sys
import tempfile
import unittest

DATA = Path(__file__).resolve().parents[1] / "research"
sys.path.insert(0, str(DATA))
import recount


class StudyTests(unittest.TestCase):
    def test_frozen_result(self):
        observed = recount.summarize()
        self.assertEqual(observed, json.loads((DATA / "summary.json").read_text()))
        self.assertEqual((observed["trials"], observed["ended"]), (180, 179))
        self.assertEqual(observed["models"]["GPT-6.2"]["primary"]["p_holm"], 0.0126953125)
        self.assertEqual(observed["models"]["GPT-5.6"]["completed_only"]["pairs"], 29)

    def test_duplicate_and_incomplete(self):
        rows = (DATA / "trials.csv").read_text().splitlines()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trials.csv"
            for data in (rows[:-1], rows[:-1]+[rows[1]]):
                path.write_text("\n".join(data))
                with self.assertRaises(ValueError):
                    recount.load(path)
