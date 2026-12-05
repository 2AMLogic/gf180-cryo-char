#!/usr/bin/env bash
#
# Dummy-fill one GDS with the template's GF180D fill deck on the Spot batch
# fleet (issue #93). The heavy run never executes here; see layout/README.md.
#
#   layout/fill.sh check
#   layout/fill.sh submit --gds FILE --label NAME [--group ID] [--wait SECONDS]
#   layout/fill.sh collect GROUP [--wait SECONDS]
#   layout/fill.sh record SHARD_DIR --unfilled FILE [--reference FILE] [--as-die]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
exec python3 -m layout.spot fill "$@"
