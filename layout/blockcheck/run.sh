#!/usr/bin/env bash
#
# Run the block-level LVS and DRC on one pad-free block, on the Spot batch
# fleet (issue #405). The heavy run never executes here; see
# layout/block/README.md.
#
#   layout/blockcheck/run.sh check
#   layout/blockcheck/run.sh submit --gds FILE --def FILE --label NAME --top cryo_char_block [--break INST.PIN] [--join FILE] [--budget lvs=S,drc=S,density=S,antenna=S]
#   layout/blockcheck/run.sh collect GROUP [--wait SECONDS]
#   layout/blockcheck/run.sh record SHARD_DIR
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"
exec python3 -m layout.spot blockcheck "$@"
