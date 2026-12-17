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

# Pick up new Python requirements after a `git pull` (quietly; once per change).
if [ requirements.txt -nt .venv/.requirements-installed ]; then
  .venv/bin/pip install -q -r requirements.txt && touch .venv/.requirements-installed
fi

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

# After the Mac wakes, Wi-Fi can take a while to come back. Wait for Wyndham to be
# reachable (up to 10 minutes) instead of burning attempts on net::ERR_* errors.
wait_for_network() {
  local i
  for i in $(seq 1 "${NET_WAIT_TRIES:-20}"); do
    if curl -s -o /dev/null --max-time 10 https://clubwyndham.wyndhamdestinations.com/; then
      [ "$i" -gt 1 ] && echo "Network is up."
      return 0
    fi
    [ "$i" -eq 1 ] && echo "No internet yet; waiting up to 10 minutes..."
    sleep "${NET_WAIT_SLEEP:-30}"
  done
  return 1
}

run() { rm -rf "$OUT/site"; .venv/bin/python sync.py --out "$OUT/site" "$@"; }
needs_code() {
  notify "Club Wyndham wants a verification code. In Terminal: cd $PWD && ./run_sync.sh --check-signin"
  exit "$NEEDS_CODE"
}

rc=1
for wait in ${RETRY_WAITS:-0 120 300}; do      # 3 attempts: now, +2 min, +5 min
  if [ "$wait" -gt 0 ]; then
    echo "Run failed; retrying in $((wait / 60)) minutes..."
    sleep "$wait"
  fi
  if ! wait_for_network; then
    echo "SKIPPED: no internet connection for 10 minutes; the last published feeds stay live."
    exit 0                                       # not a sync failure; no notification
  fi
  rc=0; run "$@" || rc=$?
  [ "$rc" -eq "$NEEDS_CODE" ] && needs_code       # retrying can't help
  [ "$rc" -eq 0 ] && break
done
if [ "$rc" -ne 0 ]; then
  notify "Sync failed 3 times. ./run_sync.sh --status for details (log: $LOG)"
  exit "$rc"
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
