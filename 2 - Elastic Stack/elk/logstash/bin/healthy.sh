#!/bin/sh
set -eu

api=http://127.0.0.1:9600
status=$(curl --fail --silent --max-time 3 "$api/_health_report")
echo "$status" | grep -oE '"status"[[:space:]]*:[[:space:]]*"[^"]+"' | head -n 1 | grep -Eq '"status"[[:space:]]*:[[:space:]]*"green"'

pipelines=$(curl --fail --silent --max-time 3 "$api/_node/stats/pipelines")
for pipeline in consumption-2023 consumption-2024 generation-2023 generation-2024 weather-2023 weather-2024 energy-hourly; do
    echo "$pipelines" | grep -Fq "\"$pipeline\":"
done
