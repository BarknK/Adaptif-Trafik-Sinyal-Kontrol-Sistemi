import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from experiments.compact_evidence import restore_local, expanded, BUNDLE, digest, MANIFEST_SHA256


class PortableEvidence(unittest.TestCase):
    def test_offline_import_uses_standard_library_only(self):
        subprocess.run([sys.executable, "-B", "-S", "-c",
                        "import experiments.verify_matrix,sys; assert 'experiments.run_matrix' not in sys.modules"],
                       check=True)

    def test_preserves_order_and_bytes(self):
        rows = [{"stream": "raw", "record": {"k": k}} for k in ["a", "ç", "b"]]
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "source"
            restore_local(rows, "1 -1 2", "raw", path)
            self.assertEqual(path.read_bytes(), '{"k": "ç"}\n{"k": "a"}\n{"k": "b"}\n'.encode())

    def test_reject_incomplete_or_duplicate_order(self):
        with TemporaryDirectory() as tmp:
            for index in ["0", "0 0", "-1 1", "0 2"]:
                with self.assertRaises(ValueError):
                    restore_local([{"stream": "raw", "record": {}}] * 2, index, "raw", Path(tmp) / "out")

    def test_original_manifest_and_fresh_runs(self):
        self.assertEqual(digest(BUNDLE / "manifest.json"), MANIFEST_SHA256)
        with TemporaryDirectory() as tmp, expanded(Path(tmp)) as path:
            self.assertEqual(path, Path(tmp))
