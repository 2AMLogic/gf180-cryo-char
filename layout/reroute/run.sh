#!/usr/bin/env bash
#
# Re-route the GF180D readout controller and replay its verification on the
# Spot batch fleet (issue #123). The heavy run never executes here; see
# layout/README.md.
#
#   layout/reroute/run.sh check
#   layout/reroute/run.sh submit [--group ID] [--wait SECONDS]
#   layout/reroute/run.sh collect GROUP [--wait SECONDS]
#   layout/reroute/run.sh record SHARD_DIR
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
exec python3 -m layout.spot reroute "$@"
