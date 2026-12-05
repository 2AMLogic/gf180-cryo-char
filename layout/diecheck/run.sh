#!/usr/bin/env bash
#
# Run the die-level LVS and DRC on one GDS, on the Spot batch fleet
# (issue #91). The heavy run never executes here; see layout/README.md.
#
#   layout/diecheck/run.sh check
#   layout/diecheck/run.sh submit --gds FILE --def FILE --label NAME [--break INST.PIN] [--budget lvs=S,drc=S,density=S,antenna=S,cup=S]
#   layout/diecheck/run.sh collect GROUP [--wait SECONDS]
#   layout/diecheck/run.sh record SHARD_DIR [--is-die]
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
exec python3 -m layout.spot diecheck "$@"
