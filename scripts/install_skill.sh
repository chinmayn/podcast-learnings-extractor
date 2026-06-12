#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
CODEX_HOME_DIR="${CODEX_HOME:-$HOME/.codex}"
TARGET_DIR="${CODEX_HOME_DIR}/skills/podlearn"

mkdir -p "${TARGET_DIR}"
cp "${REPO_ROOT}/SKILL.md" "${TARGET_DIR}/SKILL.md"

echo "Installed podlearn skill at: ${TARGET_DIR}/SKILL.md"
