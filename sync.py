#!/usr/bin/env python3
"""Fetch Club Wyndham availability and write one Airbnb .ics feed per listing.

Usage:
  python sync.py --out public                      # live fetch (needs credentials)
  python sync.py --out public --from-json data.json  # build from saved data (testing)
  python sync.py --out public --save-json data.json  # also save the raw fetch
  python sync.py --dry-run                         # show what would change; publish nothing
  python sync.py --check-signin                    # sign in only (enter a texted code if asked)
  python sync.py --status                          # summarize recent scheduled runs

Environment:
  WYNDHAM_USERNAME, WYNDHAM_PASSWORD  Club Wyndham sign-in (every run)
  WYNDHAM_PROFILE                     persistent browser profile (default: .wyndham-profile)
  FEED_TOKEN                          secret path segment for the published feeds
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import sys
from zoneinfo import ZoneInfo

import yaml

from feeds import Block, FeedError, Listing, build_all, diff_feeds, summarize_dates

ROOT = pathlib.Path(__file__).parent


def load_config():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text())
    listings = [Listing(slug=l["slug"], resort=l["resort"], labels=l.get("labels") or [],
                        airbnb_title=l.get("airbnb_title", ""),
                        min_available=int(l.get("min_available", 1)),
                        allow_no_inventory=bool(l.get("allow_no_inventory", False)))
                for l in cfg["listings"]]
    slugs = [l.slug for l in listings]
    if len(slugs) != len(set(slugs)):
        sys.exit("config.yaml: listing slugs must be unique")
    for l in listings:
        if l.resort not in cfg["resorts"]:
            sys.exit(f"config.yaml: listing {l.slug} uses unknown resort {l.resort!r}")
    raw_blocks = (yaml.safe_load((ROOT / "blocks.yaml").read_text()) or {}).get("blocks") or []
    blocks = [Block(listing=str(b["listing"]), start=_date(b["start"]), end=_date(b["end"]),
                    reason=b.get("reason", "")) for b in raw_blocks]
    return cfg, listings, blocks


def _date(v) -> dt.date:
    return v if isinstance(v, dt.date) else dt.date.fromisoformat(str(v))


EXIT_NEEDS_CODE = 3   # run_sync.sh uses this to send a specific notification


def feed_base(cfg) -> str | None:
    token = os.environ.get("FEED_TOKEN", "").strip("/")
    base = (cfg.get("pages_url") or "").rstrip("/")
    return f"{base}/{token}" if base and token else None


def make_client(cfg, headed: bool):
    from wyndham_client import WyndhamClient
    return WyndhamClient(
        profile_dir=os.environ.get("WYNDHAM_PROFILE", str(ROOT / ".wyndham-profile")),
        username=os.environ.get("WYNDHAM_USERNAME"),
        password=os.environ.get("WYNDHAM_PASSWORD"),
        consumer_type=cfg.get("consumer_type", "REF|CLUB WYNDHAM PLUS"),
        headless=not headed,
        interactive=sys.stdin.isatty(),
    )


def fail(e: Exception):
    from wyndham_client import MfaRequired
    print(f"ERROR: {e}", file=sys.stderr)
    sys.exit(EXIT_NEEDS_CODE if isinstance(e, MfaRequired) else 1)


def dry_run_report(cfg, listings, feeds, today: dt.date, days: int) -> None:
    import urllib.request
    base = feed_base(cfg)
    print(f"\nDry run: changes Airbnb would see over the next {days} nights "
          f"(compared with the feeds published now):")
    for l in listings:
        new_ics, open_n = feeds[l.slug]
        if not base:
            print(f"  {l.slug}: {open_n} open nights (no FEED_TOKEN/pages_url, can't compare)")
            continue
        try:
            with urllib.request.urlopen(f"{base}/{l.slug}.ics", timeout=15) as r:
                old_ics = r.read().decode()
        except Exception as e:  # noqa: BLE001
            print(f"  {l.slug}: couldn't read the published feed ({e})")
            continue
        opening, closing = diff_feeds(old_ics, new_ics, today, days)
        if not opening and not closing:
            print(f"  {l.slug:40s} no change")
            continue
        print(f"  {l.slug}:")
        if opening:
            print(f"      would OPEN  {len(opening):3d}: {summarize_dates(opening)}")
        if closing:
            print(f"      would BLOCK {len(closing):3d}: {summarize_dates(closing)}")
    print("Nothing was published.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="public")
    ap.add_argument("--from-json", help="build feeds from a saved fetch instead of calling Wyndham")
    ap.add_argument("--save-json", help="save the raw Wyndham data here")
    ap.add_argument("--today", help="override today's date (YYYY-MM-DD), for testing")
    ap.add_argument("--headed", action="store_true", help="show the browser while fetching")
    ap.add_argument("--dry-run", action="store_true",
                    help="fetch and build, then show what would change vs. the published feeds; write nothing")
    ap.add_argument("--dry-run-days", type=int, default=120, help="how far ahead the dry run compares")
    ap.add_argument("--check-signin", action="store_true",
                    help="only sign in to Club Wyndham and reach the availability API")
    ap.add_argument("--status", action="store_true", help="summarize recent scheduled runs")
    ap.add_argument("--days", type=int, default=7, help="days of history for --status")
    args = ap.parse_args()

    cfg, listings, blocks = load_config()
    tz = ZoneInfo(cfg.get("timezone", "America/New_York"))
    now = dt.datetime.now(tz)
    today = dt.date.fromisoformat(args.today) if args.today else now.date()
    horizon = int(cfg.get("feed_horizon_days", 730))
    resorts = {k: v["product_id"] for k, v in cfg["resorts"].items()
               if any(l.resort == k for l in listings)}

    if args.status:
        import status
        base = feed_base(cfg)
        print(status.report(args.days, f"{base}/last-sync.txt" if base else None))
        return

    if args.check_signin:
        from wyndham_client import WyndhamError
        try:
            make_client(cfg, args.headed).check_signin(next(iter(resorts.values())))
        except WyndhamError as e:
            fail(e)
        print("Sign-in OK: Club Wyndham accepted this Mac without a verification code.")
        return

    if args.from_json:
        data = json.loads(pathlib.Path(args.from_json).read_text())
    else:
        from wyndham_client import WyndhamError
        # Wyndham's window is ~15 months; ask for 16 and let the rest be blocked.
        try:
            data = make_client(cfg, args.headed).fetch(resorts, today, today + dt.timedelta(days=490))
        except WyndhamError as e:
            fail(e)
    if args.save_json:
        pathlib.Path(args.save_json).write_text(json.dumps(data))

    try:
        feeds = build_all(listings, data, blocks, today, horizon, now)
    except FeedError as e:
        sys.exit(f"ERROR: {e}")

    print(f"Feeds for {today} (horizon {horizon} nights):")
    for l in listings:
        print(f"  {l.slug:40s} {feeds[l.slug][1]:4d} open nights")

    if args.dry_run:
        dry_run_report(cfg, listings, feeds, today, args.dry_run_days)
        return

    token = os.environ.get("FEED_TOKEN", "").strip("/")
    out = pathlib.Path(args.out) / token if token else pathlib.Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for l in listings:
        (out / f"{l.slug}.ics").write_text(feeds[l.slug][0], newline="")
    # Keep Pages from listing anything useful at the site root.
    (pathlib.Path(args.out) / "index.html").write_text("<!doctype html><title>.</title>\n")
    (pathlib.Path(args.out) / ".nojekyll").write_text("")
    (out / "last-sync.txt").write_text(now.isoformat() + "\n")


if __name__ == "__main__":
    main()
