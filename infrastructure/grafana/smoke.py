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


def inspect_frames(response, id_field, *, expect_empty=False, expected_tls=None):
    result = response["results"]["A"]
    if result.get("error"):
        raise ValueError(result["error"])
    seen = set()
    observed_tls = set()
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
        if expected_tls is not None:
            observed_tls.update(columns["intersection_id"])
        if id_field == "metric_id":
            null_pairs += sum(speed is None and waiting is None for speed, waiting in
                              zip(columns["mean_speed_mps"], columns["mean_waiting_time_s"], strict=True))
    if expect_empty and seen:
        raise ValueError(f"expected no rows for {id_field}; got {len(seen)}")
    if not expect_empty and not seen:
        raise ValueError(f"no rows returned for {id_field}; check run, intersections and UTC range")
    if expected_tls is not None and observed_tls != set(expected_tls):
        raise ValueError("Grafana intersection coverage differs")
    return len(seen), null_pairs


def query_rows(args, auth, sql):
    result = request(args.url, auth, "/api/ds/query", {
        "from": str(args.start), "to": str(args.end), "queries": [{
            "refId": "A", "datasource": {"uid": UID, "type": PLUGIN},
            "queryType": "table", "editorType": "sql", "format": 1, "rawSql": sql,
        }],
    })
    return result


def rows_of(response):
    result = response["results"]["A"]
    if result.get("error"):
        raise ValueError(result["error"])
    for frame in result.get("frames", ()):
        names = [f["name"] for f in frame["schema"]["fields"]]
        for values in zip(*frame["data"]["values"], strict=True):
            yield dict(zip(names, values, strict=True))


def check_dashboard(args, auth, intersections, changes):
    # Confirm the new dashboard is actually provisioned before testing its SQL.
    doc = request(args.url, auth, "/api/dashboards/uid/golcuk-d130-traffic")
    panels = {p["id"]: p for p in doc["dashboard"]["panels"]}
    if panels[7]["type"] != "state-timeline":
        raise ValueError("Missing state timeline")
    def read(target):
        sql = target["rawSql"].replace("${run_id:sqlstring}", f"'{args.run_id}'")
        return list(rows_of(query_rows(args, auth, sql.replace("${intersection:sqlstring}", intersections))))
    overview = read(panels[1]["targets"][0])
    active = {r["Kavşak"]: r["Etkin plan"] for r in overview}
    if len(active) != len(args.intersection) or any(not v or v == "Veri yok" for v in active.values()):
        raise ValueError("Incomplete active signal programs")
    observed = {}
    transitions = 0
    for target in panels[7]["targets"]:
        rows = read(target)
        if not rows:
            continue
        label, = [name for name in rows[0] if name != "time"]
        plans = [row[label] for row in rows]
        if plans[0] != args.initial_program:
            raise ValueError("Initial plan was not observed")
        observed[label] = plans[-1]
        transitions += sum(left != right for left, right in zip(plans, plans[1:]))
    if observed != active or transitions != changes:
        raise ValueError(f"Signal history differs from overview or applied events ({transitions}/{changes})")
    return len(active)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-id", required=True, type=UUID)
    parser.add_argument("--from", dest="start", required=True, type=timestamp)
    parser.add_argument("--to", dest="end", required=True, type=timestamp)
    parser.add_argument("--intersection", action="append", required=True)
    parser.add_argument("--require-intersections", action="store_true")
    parser.add_argument("--expect-no-applied", action="store_true",
                        help="Require window data and zero applied events for a baseline or no-change run.")
    parser.add_argument("--url", default="http://127.0.0.1:3000")
    parser.add_argument("--check-dashboard", action="store_true")
    parser.add_argument("--initial-program")
    args = parser.parse_args()
    if args.check_dashboard and not args.initial_program:
        parser.error("provide --initial-program for dashboard verification")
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
        files = [("window_metrics.sql", "metric_id"), ("applied_events.sql", "event_id")]
        if args.check_dashboard:
            files.append(("signal_samples.sql", "observation_id"))
        for file, id_field in files:
            sql = (ROOT / "queries" / file).read_text(encoding="utf-8")
            sql = sql.replace("__RUN_ID__", str(args.run_id)).replace("__INTERSECTIONS__", intersections)
            response = query_rows(args, authorization, sql)
            count, null_pairs = inspect_frames(
                response, id_field,
                expected_tls=args.intersection if args.require_intersections and id_field in ("metric_id", "observation_id") else None,
                expect_empty=args.expect_no_applied and id_field == "event_id",
            )
            if id_field == "event_id":
                applied = count
            print(json.dumps({"query": file, "rows": count, "null_speed_waiting_pairs": null_pairs}
                             if id_field == "metric_id" else {"query": file, "rows": count}))
        if args.check_dashboard:
            count = check_dashboard(args, authorization, intersections, applied)
            print(json.dumps({"query": "dashboard", "rows": count}))
    except (ValueError, TypeError, KeyError, IndexError, HTTPException, OSError) as error:
        print(f"Grafana smoke failed: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
