#!/usr/bin/env bash
set -euo pipefail
# Paths are supplied as data, never interpolated into shell code.
fail() { printf '%s\n' 'Invalid workspace input or scan error.' >&2; exit 2; }
workspace="$(realpath -e -- "${GITHUB_WORKSPACE:?}")" || fail
inside() {
  local value="$1" resolved
  [[ -n "$value" && "$value" != /* ]] || fail
  resolved="$(realpath -e -- "$workspace/$value" 2>/dev/null)" || fail
  [[ "$resolved" == "$workspace" || "$resolved" == "$workspace/"* ]] || fail
  printf '%s' "$resolved"
}
baseline="$(inside "${INPUT_BASELINE:?}")" || fail
candidate="$(inside "${INPUT_CANDIDATE:?}")" || fail
[[ -f "$baseline" && -f "$candidate" ]] || fail
tmp="$(mktemp -d "${RUNNER_TEMP:-${TMPDIR:-/tmp}}/sideeffectlens.XXXXXXXX" 2>/dev/null)" || fail
trap 'rm -rf -- "$tmp"' EXIT
cd "${GITHUB_ACTION_PATH:?}"
status=0
python3 -E -s -m sideeffectlens compare "$baseline" "$candidate" --out "$tmp/comparison.json" >/dev/null 2>&1 || status=$?
case "$status" in
  0) printf '%s\n' 'No regression in the comparison.' ;;
  1) printf '%s\n' 'Regression or difference detected.' >&2 ;;
  *) fail ;;
esac
exit "$status"
