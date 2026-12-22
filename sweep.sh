#!/usr/bin/env bash
# Run inside nix develop. The sweep includes exhaust, wiring and witness regressions.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
exec python -m extlaser.sweep "$@"
