# Wyndham → Airbnb availability sync

Aaron's tool that keeps 12 Airbnb listings' calendars in step with his Club Wyndham
owner availability. Every night Wyndham can't supply a listing's suite type is published
as BLOCKED in that listing's .ics feed; Airbnb imports the feeds. Guests book by request,
so the feed only has to be approximately current.

## How it runs (do not redesign without asking)

- **Runs on Aaron's Mac**, not in the cloud: launchd (`setup_mac.sh` installs it) runs
  `run_sync.sh` at 1:23, 7:23, 13:23, 19:23; missed times run on wake.
- `run_sync.sh` → `sync.py` → `wyndham_client.py` (Playwright) → `feeds.py` (pure logic)
  → force-pushes the feeds to the `gh-pages` branch → GitHub Pages
  (`https://thecurtis76.github.io/wyndham-airbnb-sync/<FEED_TOKEN>/<slug>.ics`).
- Secrets (Wyndham username/password, FEED_TOKEN) live only in the macOS login Keychain,
  service `wyndham-airbnb-sync`. Never write them to files, logs, commits or chat.
- Log: `~/Library/Logs/wyndham-airbnb-sync.log`. Debug screenshots: `debug/`.

## Hard-won facts about Club Wyndham (verified Nov 2026)

- **Okta MFA:** any new or headless browser gets a texted-code challenge. GitHub Actions
  runners can never pass it. What works: a **persistent profile** (`.wyndham-profile/`,
  `launch_persistent_context`) on this Mac, verified once interactively with "don't ask
  again". Never click "Send code" in a non-interactive run; exit with `MfaRequired`
  (sync.py exit code 3) so run_sync.sh sends the "needs a code" notification.
- **Sessions last about an hour**, so every run signs in at the login page.
  Signed-out owner pages do NOT redirect to login in headless Chrome; they render as a
  visitor. Detect signed-in by "Log Out" in the page, not by URL.
- Use `channel="chromium"` (full Chrome, new-headless) with a normal UA; the default
  headless shell announces "HeadlessChrome" and the site runs Akamai bot management.
- The Okta form often ignores the first submit (about half of runs in Dec 2026; page
  script errors such as `FS is not defined`, or the widget re-rendering and wiping the
  typed values). `_login` refills until the values stick, clicks the real submit button,
  and treats "still on the form after 20 s" as ignored; `_open_calendar` tries 3 times.
- After sign-in Wyndham passes through `/us/en/loading` and can take over a minute to
  render `/owner/account`; reading `innerText` can fail meanwhile. Waits are 90-120 s and
  `_state` falls back to a visible "Log Out" control.
- Wyndham sometimes redirects to `/us/en/down-for-maintenance`; that's reported as
  "down for maintenance", not retried as a sign-in problem.
- Most other failures were the Mac's network right after wake (`net::ERR_INTERNET_DISCONNECTED`,
  `ERR_NETWORK_CHANGED`, goto timeouts). run_sync.sh waits up to 10 min for the network
  (logs `SKIPPED:` and exits 0 without notifying if it never comes up), then makes 3
  attempts (now, +2 min, +5 min). Playwright errors become one-line `WyndhamError`s.
- **Availability API:** `POST api.wvc.wyndhamdestinations.com/resort-operations/v3/resorts/calendar/availability`
  with `{productId, startDate, endDate, partyId, consumerTypes:["REF|CLUB WYNDHAM PLUS"]}`.
  ~31 days max per request (longer = "Invalid Search Criteria"). Window is ~15 months.
  Per night: `inventoryOfferings[].invenOffrngLabel` + `availableCount`; sum per label.
- Auth headers are captured from the calendar page's own `availability-dates` request.
  **Replay only `X-*`, `Authorization`, `Content-Type`, `Accept`.** Copying browser-added
  headers (sec-ch-*, priority) makes the cross-origin fetch fail CORS ("Failed to fetch").
- Suite labels differ by resort (see the comment atop `config.yaml`). Avon has no studios
  (that listing is intentionally always blocked and not connected in Airbnb). Presidential
  listings count both regular and "(Presidential Reserve)" labels.

## Airbnb side

- Feeds are connected per listing as an imported calendar named "Wyndham"
  (Calendar → Availability → Connect calendars). Airbnb pulls on its own schedule.
- Airbnb can leave a night blocked after it disappears from a feed; it must be cleared by hand.

## Mac gotchas

- Keep the repo outside ~/Documents, ~/Desktop, ~/Downloads (macOS privacy blocks launchd).
  Current location: `~/Projects/wyndham-airbnb-sync`.
- zsh doesn't treat pasted `# comments` as comments: never put comments after commands
  Aaron will paste.
- Moving the folder breaks `.venv`; `setup_mac.sh` rebuilds it.

## Commands

```bash
./run_sync.sh --status         # last 7 days of scheduled runs, feed age, next run
./run_sync.sh --check-signin   # sign in only; prompts for a texted code if needed (Terminal only)
./run_sync.sh --dry-run        # fetch + show nights that would open/close; publishes nothing
./run_sync.sh                  # real run: fetch + publish
.venv/bin/python -m unittest discover tests
.venv/bin/python sync.py --from-json tests/fixture_2026-11-12.json --today 2026-11-13 --dry-run
```

## Done criteria for any change

1. `python -m unittest discover tests` passes.
2. `./run_sync.sh --dry-run` succeeds against live Wyndham, and its output is shown to
   Aaron (open-night counts plus what would change). For changes that can't touch live
   Wyndham, the fixture dry run above instead.
3. Commit with a descriptive message. Only then publish (`./run_sync.sh`) if asked.

## Don'ts

- Don't move the sync back to GitHub Actions or any cloud runner (MFA, see above).
- Don't shrink the safety checks in `feeds.validate`: refusing to publish keeps the last
  good feeds live, which is the right failure mode.
- Don't run more often than a few times a day; it's Aaron's owner account.
