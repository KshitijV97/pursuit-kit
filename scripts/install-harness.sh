#!/bin/bash
# Run from any directory. Keep local destinations out of version control.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-both}" in
  both) clients=(codex claude);;
  codex|claude) clients=("$1");;
  -h|--help) echo 'Usage: bash scripts/install-harness.sh [both|codex|claude]
Set PURSUIT_ORIGIN and PURSUIT_AUTH or copy scripts/harness.env.example to .pursuit-kit/harness.env.
Install requirements-harness.txt first. HARNESS_PYTHON can override .venv/bin/python.'; exit 0;;
  *) echo 'Choose both, codex or claude.' >&2; exit 2;;
esac
if [[ -f .pursuit-kit/harness.env ]]; then
  # Treat this file as data, never as shell commands.
  while IFS='=' read -r key value || [[ -n "$key" ]]; do
    case "$key" in
      PURSUIT_ORIGIN) : "${PURSUIT_ORIGIN:=$value}";;
      PURSUIT_AUTH) : "${PURSUIT_AUTH:=$value}";;
      ''|'#'*) ;;
      *) echo 'Unexpected field in harness.env' >&2; exit 2;;
    esac
  done < .pursuit-kit/harness.env
fi
: "${PURSUIT_ORIGIN:?Set PURSUIT_ORIGIN or see --help}"
: "${PURSUIT_AUTH:?Set PURSUIT_AUTH or see --help}"
py="${HARNESS_PYTHON:-$PWD/.venv/bin/python}"
[[ "$py" = /* && -x "$py" ]] || { echo 'Install requirements-harness.txt in .venv or specify an absolute HARNESS_PYTHON path.' >&2; exit 1; }
"$py" - "$PURSUIT_ORIGIN" "$PURSUIT_AUTH" <<'PY'
import sys
from desktop.account import Target, SetupError
try:
    Target(*sys.argv[1:], "Codex", 19877)
except SetupError:
    sys.exit("Expected two HTTPS origins without paths, credentials or trailing slashes.")
if sys.platform != "darwin":
    sys.exit("Private onboarding requires macOS.")
import desktop.bridge, desktop.wizard
from keyring.backends.macOS import Keyring
if not Keyring.viable:
    sys.exit("macOS Keychain unavailable.")
PY
for client in "${clients[@]}"; do
  command -v "$client" >/dev/null || { echo "Missing CLI: $client" >&2; exit 1; }
done
name=pursuit-kit-harness
for client in "${clients[@]}"; do
  if "$client" mcp get "$name" >/dev/null 2>&1; then
    echo "$client already has $name. Left unchanged. Check its path if you moved the checkout."
    continue
  fi
  if [[ "$client" = codex ]]; then
    args=(mcp add "$name")
    label=Codex
  else
    args=(mcp add --scope local --transport stdio "$name")
    label="Claude Code"
  fi
  "$client" "${args[@]}" -- "$py" "$PWD/harness_mcp.py" --client "$label" --origin "$PURSUIT_ORIGIN" --auth "$PURSUIT_AUTH"
  "$client" mcp get "$name" >/dev/null
done
echo 'Start a fresh client session and ask "Use pursuit-kit-harness to start onboarding."'
