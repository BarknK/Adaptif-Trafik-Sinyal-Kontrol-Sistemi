"""Restore WP22 JSONL in original producer order and decompress SUMO summaries.

Only duplicate payloads are shared. Original file hashes are in the unchanged
manifest. Fresh standalone runs continue to use uncompressed local files.
"""
import argparse
from contextlib import contextmanager
import gzip
from hashlib import file_digest
from itertools import accumulate
import json
import lzma
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from scripts.wp21_checks import check

BUNDLE = Path(__file__).resolve().parent / "evidence" / "wp22"
MANIFEST_SHA256 = "74943f0af6b9032515e913f0a6ef3ce9bb2ce1b9cf3142de02011ad44bfe5b97"


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def restore_local(snapshot, deltas, stream, output):
    records = [row["record"] for row in snapshot if row["stream"] == stream]
    order = list(accumulate(map(int, deltas.split())))
    check(sorted(order) == list(range(len(records))), "invalid local record order")
    with output.open("xb") as file:
        for index in order:
            file.write((json.dumps(records[index], ensure_ascii=False) + "\n").encode("utf-8"))


def expand(source, destination):
    """Write into a new directory only. Never alter archived evidence."""
    check(not destination.resolve().is_relative_to(source.resolve()), "choose a separate export directory")
    check(digest(source / "manifest.json") == MANIFEST_SHA256, "unexpected archived manifest")
    copytree(source, destination)
    manifest = json.loads((destination / "manifest.json").read_bytes())
    for entry in manifest["cases"].values():
        case, = [a for a in entry["attempts"] if a["status"] == "success"]
        folder = destination / case["directory"]
        hashes = case["evidence_sha256"]
        kafka = folder / "kafka.jsonl.gz"
        check(digest(kafka) == hashes[kafka.name], f"Kafka checksum mismatch in {folder.name}")
        stream, name = ("raw", "raw-local.jsonl") if case["mode"] == "fixed_time" else ("control", "control.jsonl")
        order = folder / (name + ".order")
        with gzip.open(kafka, "rt", encoding="utf-8") as rows:
            restore_local(map(json.loads, rows), order.read_text(encoding="ascii"), stream, folder / name)
        packed = folder / "summary.xml.xz"
        with lzma.open(packed) as xml, (folder / "summary.xml").open("xb") as output:
            data = xml.read(2_000_001)
            check(len(data) <= 2_000_000, "unexpected SUMO summary size")
            output.write(data)
        for filename, checksum in hashes.items():
            check(digest(folder / filename) == checksum, f"evidence checksum mismatch: {folder.name}/{filename}")
        order.unlink()
        packed.unlink()
    (destination / "COMPACT.txt").unlink()


@contextmanager
def expanded(directory):
    if not (directory / "COMPACT.txt").is_file():
        yield directory
        return
    with TemporaryDirectory(prefix="wp22-") as temporary:
        target = Path(temporary) / "data"
        expand(directory, target)
        yield target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        expand(BUNDLE, args.destination)
    except (OSError, ValueError, KeyError, EOFError, lzma.LZMAError) as error:
        parser.exit(1, f"WP22: {error}\n")
    print(f"18 cases restored and checked: {args.destination}")
