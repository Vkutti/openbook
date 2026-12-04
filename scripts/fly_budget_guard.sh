#!/usr/bin/env bash
# Free-plan anti-PAYG guardrails for openbook-ase.
#
# Fly Free (~$5/mo): exceeding the allowance auto-upgrades to Pay As You Go and
# bills the *entire* month. This script cannot read the invoice from flyctl, so
# it enforces infrastructure invariants and an explicit kill switch.
#
# Usage:
#   ./scripts/fly_budget_guard.sh check|stop|status
#
# Kill switch (stops Machines, blocks RTH start when set in GitHub Actions env):
#   ASE_FLY_BUDGET_FORCE_STOP=1
#
# Also set a Fly dashboard spend alert at $4:
#   https://fly.io/dashboard/personal/billing

set -euo pipefail

APP="${FLY_APP:-openbook-ase}"
MAX_MACHINES="${ASE_FLY_MAX_MACHINES:-1}"
MAX_MEMORY_MB="${ASE_FLY_MAX_MEMORY_MB:-512}"

die() { echo "error: $*" >&2; exit 1; }
need() { command -v "$1" >/dev/null || die "missing $1"; }

need flyctl
need python3

force_stop() {
  echo "BUDGET FORCE STOP — stopping all machines on ${APP}"
  mapfile -t IDS < <(flyctl machine list --app "$APP" --json | python3 -c 'import json,sys; print("\n".join(r["id"] for r in json.load(sys.stdin)))')
  for id in "${IDS[@]:-}"; do
    [[ -n "$id" ]] || continue
    flyctl machine stop "$id" --app "$APP" || true
  done
}

check_invariants() {
  local json count mem bad
  json="$(flyctl machine list --app "$APP" --json)"
  count="$(python3 -c 'import json,sys; print(len(json.load(sys.stdin)))' <<<"$json")"
  echo "machines=${count} (max ${MAX_MACHINES})"
  if [[ "$count" -gt "$MAX_MACHINES" ]]; then
    die "too many machines (${count}>${MAX_MACHINES}) — destroy extras to stay on Free"
  fi

  bad="$(MAX_MEMORY_MB="$MAX_MEMORY_MB" python3 -c '
import json, os, sys
max_mb = int(os.environ["MAX_MEMORY_MB"])
rows = json.load(sys.stdin)
bad = []
for r in rows:
    guest = ((r.get("config") or {}).get("guest") or {})
    mb = int(guest.get("memory_mb") or 0)
    if mb > max_mb:
        bad.append("%s: %sMB" % (r.get("id"), mb))
print("\n".join(bad))
' <<<"$json")"
  if [[ -n "$bad" ]]; then
    die "memory above ${MAX_MEMORY_MB}MB Free budget cap:
$bad
Run: fly scale memory ${MAX_MEMORY_MB} -a ${APP}"
  fi
  echo "memory ok (<= ${MAX_MEMORY_MB}MB)"
}

cmd="${1:-check}"
case "$cmd" in
  status)
    flyctl status --app "$APP"
    flyctl machine list --app "$APP"
    ;;
  stop)
    force_stop
    ;;
  check)
    if [[ "${ASE_FLY_BUDGET_FORCE_STOP:-}" =~ ^(1|true|yes|on)$ ]]; then
      force_stop
      exit 0
    fi
    check_invariants
    echo "ok — remember dashboard spend alert at \$4 and never upgrade to Pay As You Go"
    ;;
  *)
    die "usage: $0 check|stop|status"
    ;;
esac
