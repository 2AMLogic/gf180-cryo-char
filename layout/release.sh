#!/usr/bin/env bash
#
# The tape-out delivery of the die layout/die.json names (issue #4): say
# whether it may be released, stage it for a tag, verify a staged or a
# published copy against the tagged commit. Nothing here runs a heavy job,
# touches the fleet or writes to the forge; see layout/README.md.
#
#   layout/release.sh check
#   layout/release.sh stage --tag TAG -o DIR [--gds FILE] [--allow-empty-template]
#   layout/release.sh verify --at REV DIR
#
# Relative paths stay relative to the caller's directory, so this wrapper
# does not cd into the repository before exec'ing the module.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

exec env PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}" python3 -m layout.release "$@"
