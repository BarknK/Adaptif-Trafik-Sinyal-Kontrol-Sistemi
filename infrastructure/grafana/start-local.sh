#!/usr/bin/env bash
set -euo pipefail

project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
: "${GRAFANA_HOME:?Set GRAFANA_HOME to the unpacked Grafana home directory}"
: "${GF_SECURITY_ADMIN_PASSWORD:?Set a Grafana admin password}"
: "${GF_SECURITY_SECRET_KEY:?Set a persistent Grafana encryption key}"
: "${GRAFANA_CLICKHOUSE_PASSWORD:?Set the ClickHouse grafana_reader password}"
export GRAFANA_CLICKHOUSE_HOST="${GRAFANA_CLICKHOUSE_HOST:-127.0.0.1}"
export GRAFANA_CLICKHOUSE_PORT="${GRAFANA_CLICKHOUSE_PORT:-9000}"
export GRAFANA_CLICKHOUSE_DATABASE="${GRAFANA_CLICKHOUSE_DATABASE:-traffic_analytics}"
export GRAFANA_TRAFFIC_DASHBOARDS_PATH="$project/infrastructure/grafana/dashboards"
export GF_PATHS_PROVISIONING="$project/infrastructure/grafana/provisioning"
export GF_PATHS_DATA="${GF_PATHS_DATA:-$project/.local/grafana/data}"
export GF_PATHS_PLUGINS="${GF_PATHS_PLUGINS:-$GF_PATHS_DATA/plugins}"
export GF_PATHS_LOGS="${GF_PATHS_LOGS:-$GF_PATHS_DATA/log}"
exec "$GRAFANA_HOME/bin/grafana" server --homepath "$GRAFANA_HOME" \
    --config "$project/infrastructure/grafana/grafana.ini"
