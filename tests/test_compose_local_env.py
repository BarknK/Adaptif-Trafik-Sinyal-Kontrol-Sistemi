from hashlib import sha256
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import UUID

from infrastructure.compose.local_env import initialize, new_run


class ComposeLocalEnvTest(unittest.TestCase):
    def test_create_once_and_only_rotate_run_uuid(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / ".local/compose.env"
            first_uuid = initialize(path)
            first = dict(line.split("=", 1) for line in path.read_text().splitlines())
            self.assertEqual(UUID(first_uuid).version, 4)
            self.assertEqual(first_uuid, first["TRAFFIC_RUN_ID"])
            self.assertEqual(sha256(first["GRAFANA_CLICKHOUSE_PASSWORD"].encode()).hexdigest(),
                             first["GRAFANA_CLICKHOUSE_PASSWORD_SHA256"])
            for key in ("TRAFFIC_CLICKHOUSE_PASSWORD", "GF_SECURITY_ADMIN_PASSWORD", "GF_SECURITY_SECRET_KEY"):
                self.assertGreaterEqual(len(first[key]), 48)
            if os.name == "posix":
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with self.assertRaises(FileExistsError):
                initialize(path)
            second_uuid = new_run(path)
            second = dict(line.split("=", 1) for line in path.read_text().splitlines())
            self.assertNotEqual(first_uuid, second_uuid)
            self.assertEqual(second, {**first, "TRAFFIC_RUN_ID": second_uuid})

    def test_ambiguous_uuid_leaves_file_unchanged(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "compose.env"
            original = "TRAFFIC_RUN_ID=first\nTRAFFIC_RUN_ID=second\n"
            path.write_text(original)
            with self.assertRaises(ValueError):
                new_run(path)
            self.assertEqual(path.read_text(), original)


if __name__ == "__main__":
    unittest.main()
