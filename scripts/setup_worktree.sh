#!/usr/bin/env bash
# Installs the locked Python and Node dependencies into this checkout. Safe to run again.
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."
uv sync --locked
npm ci
