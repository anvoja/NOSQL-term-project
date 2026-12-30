#!/bin/sh
set -eu

data=/usr/share/logstash/data
mkdir -p "$data/checkpoints"

exec /usr/local/bin/docker-entrypoint
