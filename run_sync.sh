#!/bin/bash
# Fetch Club Wyndham availability and publish the Airbnb feeds to GitHub Pages.
#
#   ./run_sync.sh                  fetch + publish (what the schedule runs)
#   ./run_sync.sh --dry-run        fetch + show what would change on Airbnb; publish nothing
#   ./run_sync.sh --check-signin   sign in only; enter the texted code here if Okta asks
#   ./run_sync.sh --status         summary of the last 7 days of scheduled runs
#   add --headed to any of the first three to watch the browser
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export PYTHONUNBUFFERED=1   # write log lines as they happen

SERVICE=wyndham-airbnb-sync
LOG="$HOME/Library/Logs/wyndham-airbnb-sync.log"
NEEDS_CODE=3                # sync.py exit code when Okta wants a texted code
kc() {
  security find-generic-password -s "$SERVICE" -a "$1" -w 2>/dev/null || {
    echo "Missing '$1' in Keychain. Run ./setup_mac.sh first." >&2; exit 1; }
}
notify() {
  osascript -e "display notification \"$1\" with title \"Wyndham → Airbnb sync\"" >/dev/null 2>&1 || true
}

MODE=sync
for a in "$@"; do
  case "$a" in
    --dry-run) MODE=dry-run ;;
    --check-signin) MODE=check-signin ;;
    --status) MODE=status ;;
  esac
done

export FEED_TOKEN="$(kc feed-token)"
if [ "$MODE" = status ]; then
  exec .venv/bin/python sync.py --status
fi

export WYNDHAM_USERNAME="$(kc username)" WYNDHAM_PASSWORD="$(kc password)"
export WYNDHAM_PROFILE="$PWD/.wyndham-profile"

if [ "$MODE" != sync ]; then
  exec .venv/bin/python sync.py "$@"     # manual checks: no publish, no retry, no notification
fi

echo "=== $(date) ==="
OUT="$(mktemp -d)"
trap 'rm -rf "$OUT"' EXIT

run() { .venv/bin/python sync.py --out "$OUT/site" "$@"; }
rc=0; run "$@" || rc=$?
if [ "$rc" -eq "$NEEDS_CODE" ]; then
  # Retrying won't help; it needs you once.
  notify "Club Wyndham wants a verification code. In Terminal: cd $PWD && ./run_sync.sh --check-signin"
  exit "$rc"
fi
if [ "$rc" -ne 0 ]; then
  echo "Run failed; retrying once in 2 minutes..."
  sleep 120
  rm -rf "$OUT/site"
  rc=0; run "$@" || rc=$?
  if [ "$rc" -eq "$NEEDS_CODE" ]; then
    notify "Club Wyndham wants a verification code. In Terminal: cd $PWD && ./run_sync.sh --check-signin"
    exit "$rc"
  elif [ "$rc" -ne 0 ]; then
    notify "Sync failed twice. ./run_sync.sh --status for details (log: $LOG)"
    exit "$rc"
  fi
fi

# Publish: replace the gh-pages branch with this run's feeds (no history kept).
REMOTE="$(git remote get-url origin)"
(
  cd "$OUT/site"
  git init -q -b gh-pages
  git add -A
  git -c user.name="wyndham-airbnb-sync" -c user.email="noreply@users.noreply.github.com" \
      commit -qm "Feeds $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  git push -q --force "$REMOTE" gh-pages
)
echo "Published to GitHub Pages."
