"""Query both WP16 reporting views through the provisioned Grafana data source."""

import argparse
from base64 import b64encode
from contextlib import closing
from datetime import datetime
from http.client import HTTPConnection, HTTPSConnection, HTTPException
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit
from uuid import UUID

ROOT = Path(__file__).resolve().parent
UID = "traffic-clickhouse"
PLUGIN = "grafana-clickhouse-datasource"


def timestamp(value):
    try:
        date = datetime.fromisoformat(value)
        if date.utcoffset() is None:
            raise ValueError("offset is missing")
        return int(date.timestamp() * 1000)
    except (ValueError, OverflowError, OSError) as error:
        raise argparse.ArgumentTypeError("expected an ISO 8601 timestamp with timezone") from error


def request(endpoint, authorization, path, payload=None):
    url = urlsplit(endpoint)
    if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
            or url.query or url.fragment):
        raise ValueError("expected a Grafana HTTP(S) endpoint without embedded credentials")
    if url.scheme == "http" and url.hostname not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("use HTTPS for a Grafana URL outside loopback")
    connect = HTTPSConnection if url.scheme == "https" else HTTPConnection
    method = "GET" if payload is None else "POST"
    with closing(connect(url.hostname, url.port, timeout=15)) as connection:
        connection.request(method, url.path.rstrip("/") + path, body=None if payload is None else json.dumps(payload),
                           headers={"Authorization": f"Basic {authorization}", "Content-Type": "application/json"})
        with connection.getresponse() as response:
            body = response.read(8 * 1024 * 1024)
            if response.status != 200:
                raise ValueError(f"Grafana HTTP {response.status}: {body.decode(errors='replace')[:500]}")
    return json.loads(body)


def inspect_frames(response, id_field, *, expect_empty=False):
    result = response["results"]["A"]
    if result.get("error"):
        raise ValueError(result["error"])
    seen = set()
    null_pairs = 0
    for frame in result.get("frames", ()):
        metadata = frame["schema"].get("meta") or {}
        for notice in metadata.get("notices") or ():
            if notice.get("severity") == "error":
                raise ValueError(notice.get("text", "Grafana frame failed"))
        columns = {column["name"]: values for column, values in
                   zip(frame["schema"]["fields"], frame["data"]["values"], strict=True)}
        if not columns:
            continue
        if "time" not in columns:
            raise ValueError("missing Grafana time column")
        for row_id in columns[id_field]:
            if row_id is None or row_id in seen:
                raise ValueError(f"missing or duplicated {id_field}")
            seen.add(row_id)
        if id_field == "metric_id":
            null_pairs += sum(speed is None and waiting is None for speed, waiting in
                              zip(columns["mean_speed_mps"], columns["mean_waiting_time_s"], strict=True))
    if expect_empty and seen:
        raise ValueError(f"expected no rows for {id_field}; got {len(seen)}")
    if not expect_empty and not seen:
        raise ValueError(f"no rows returned for {id_field}; check run, intersections and UTC range")
    return len(seen), null_pairs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True, type=UUID)
    parser.add_argument("--from", dest="start", required=True, type=timestamp)
    parser.add_argument("--to", dest="end", required=True, type=timestamp)
    parser.add_argument("--intersection", action="append", required=True)
    parser.add_argument("--expect-no-applied", action="store_true",
                        help="Require window data and zero applied events for a baseline or no-change run.")
    parser.add_argument("--url", default="http://127.0.0.1:3000")
    args = parser.parse_args()
    if args.start >= args.end:
        parser.error("--from must precede --to")
    if not all(re.fullmatch(r"[A-Za-z0-9_-]+", item) for item in args.intersection):
        parser.error("invalid intersection ID")

    try:
        password = os.environ.get("GF_SECURITY_ADMIN_PASSWORD")
        if not password:
            raise ValueError("set GF_SECURITY_ADMIN_PASSWORD for the smoke test")
        username = os.environ.get("GF_SECURITY_ADMIN_USER") or "admin"
        authorization = b64encode(f"{username}:{password}".encode()).decode()
        health = request(args.url, authorization, f"/api/datasources/uid/{UID}/health")
        if health.get("status") != "OK":
            raise ValueError(f"data source health check failed: {health}")
        intersections = ", ".join(f"'{item}'" for item in args.intersection)
        for file, id_field in (("window_metrics.sql", "metric_id"), ("applied_events.sql", "event_id")):
            sql = (ROOT / "queries" / file).read_text(encoding="utf-8")
            sql = sql.replace("__RUN_ID__", str(args.run_id)).replace("__INTERSECTIONS__", intersections)
            response = request(args.url, authorization, "/api/ds/query", {
                "from": str(args.start), "to": str(args.end), "queries": [{
                    "refId": "A", "datasource": {"uid": UID, "type": PLUGIN},
                    "queryType": "table", "editorType": "sql", "format": 1, "rawSql": sql,
                }],
            })
            count, null_pairs = inspect_frames(
                response, id_field, expect_empty=args.expect_no_applied and id_field == "event_id",
            )
            print(json.dumps({"query": file, "rows": count, "null_speed_waiting_pairs": null_pairs}
                             if id_field == "metric_id" else {"query": file, "rows": count}))
    except (ValueError, TypeError, KeyError, HTTPException, OSError) as error:
        print(f"Grafana smoke failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
