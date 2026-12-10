---
name: sync-check
description: Health check for the Wyndham → Airbnb calendar sync — recent runs, Club Wyndham sign-in, and a dry run of what would change on Airbnb. Use when asked to check, verify or troubleshoot the sync.
---

# /sync-check

Run these from the repo root (`~/Projects/wyndham-airbnb-sync`), in order, and stop at the
first step that needs Aaron. Read CLAUDE.md first if you haven't.

1. **Recent runs:** `./run_sync.sh --status`
   Note failures, retries, how old the published feeds are.

2. **Sign-in:** `./run_sync.sh --check-signin`
   - "Sign-in OK" → continue.
   - Exit code 3 / "asked for a verification code" → STOP. You cannot enter the code
     (no Terminal input here). Tell Aaron to run `./run_sync.sh --check-signin` himself in
     Terminal and type the texted code. Do not retry; each attempt may text him.
   - Other error → read the printed `[debug]` lines and the newest file in `debug/`,
     diagnose against the "Hard-won facts" in CLAUDE.md, and propose a fix.

3. **Dry run:** `./run_sync.sh --dry-run`
   Shows per-listing open-night counts and which nights would open or close versus the
   feeds Airbnb currently reads. Nothing is published.

4. **Report** in a few lines:
   - Overall: healthy / needs attention.
   - Runs: N of M published in the last 7 days; any failure and its cause.
   - Sign-in: OK, or needs a code.
   - Dry run: listings with changes (counts and date ranges); flag anything surprising,
     e.g. a listing at 0 open nights that isn't avon-studio-presidential, or hundreds of
     nights flipping at once.
   - The one next step, if any.

Do not publish (`./run_sync.sh` with no flags), edit config.yaml/blocks.yaml, or change
code unless Aaron asks. Never print or save Keychain values.
