#!/usr/bin/env bash
set -euo pipefail
exec timeout 120s mongosh --quiet --norc --nodb --file /scripts/checks/check-cluster.js
