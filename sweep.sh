#!/usr/bin/env bash
# Run inside nix develop.
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
exec python -m extlaser.sweep "$@"
