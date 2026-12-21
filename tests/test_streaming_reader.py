from contextlib import redirect_stdout
from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from services.streaming.read_telemetry import inspect_batch


class ReaderTests(unittest.TestCase):
    def setUp(self):
        self.records = json.loads((Path(__file__).resolve().parents[1] /
                                   "docs/examples/telemetry-sumo-seed42.json").read_text())
        self.rows = [SimpleNamespace(topic="raw", partition=2, offset=i, key=b"k", kafka_utc="UTC",
                                     value=json.dumps(r).encode()) for i, r in enumerate(self.records)]

    def test_bounded_diagnostics_preserve_fields(self):
        batch = Mock()
        batch.toLocalIterator.return_value = iter(self.rows)
        output = StringIO()
        with redirect_stdout(output):
            inspect_batch(batch, 1, 1)
        sample, summary = map(json.loads, output.getvalue().splitlines())
        self.assertEqual(sample["record"], self.records[0])
        self.assertEqual((sample["partition"], sample["offset"], sample["key"]), (2, 0, "k"))
        self.assertEqual(summary["counts"], dict(vehicle=1, lane=1, intersection=1, simulation=1))

    def test_malformed_fails_with_offset_even_with_samples_off(self):
        for value in (b"null", b"[]", None, b"{}", b"bad json", b"\xff"):
            batch = Mock()
            self.rows[0].value = value
            batch.toLocalIterator.return_value = iter(self.rows)
            with self.assertRaisesRegex(ValueError, r"raw\[2\]@0"):
                inspect_batch(batch, 0, 0)
