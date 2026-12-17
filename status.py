"""Summarize recent scheduled runs from the launchd log."""
from __future__ import annotations

import datetime as dt
import pathlib
import re
import urllib.request
from dataclasses import dataclass, field

LOG = pathlib.Path.home() / "Library/Logs/wyndham-airbnb-sync.log"
SCHEDULE = [(1, 23), (7, 23), (13, 23), (19, 23)]   # keep in sync with setup_mac.sh
_HEADER = re.compile(r"^=== (.+) ===$")


@dataclass
class Run:
    started: dt.datetime
    published: bool = False
    skipped: bool = False
    retried: bool = False
    needs_code: bool = False
    error: str = ""
    lines: list[str] = field(default_factory=list)

    @property
    def result(self) -> str:
        if self.published:
            return "published (after retry)" if self.retried else "published"
        if self.skipped:
            return "skipped: Mac was offline"
        if self.needs_code:
            return "FAILED: needs verification code"
        if self.error:
            return f"FAILED: {self.error[:90]}"
        return "no result (interrupted, or still running)"


def _parse_when(s: str) -> dt.datetime | None:
    # `date` output, e.g. "Fri Nov 13 07:23:05 EST 2026"; drop the zone name.
    parts = s.split()
    if len(parts) == 6:
        parts.pop(4)
    try:
        return dt.datetime.strptime(" ".join(parts), "%a %b %d %H:%M:%S %Y")
    except ValueError:
        return None


def parse_log(text: str) -> list[Run]:
    runs: list[Run] = []
    for line in text.splitlines():
        m = _HEADER.match(line.strip())
        if m and (when := _parse_when(m.group(1))):
            runs.append(Run(started=when))
            continue
        if not runs:
            continue
        r = runs[-1]
        r.lines.append(line)
        if line.startswith("Published to GitHub Pages"):
            r.published = True
        elif line.startswith("SKIPPED:"):
            r.skipped = True
        elif line.startswith("playwright._impl._errors.") and not r.error:
            r.error = line.split(":", 1)[-1].strip()   # older runs logged raw tracebacks
        elif "retrying" in line:
            r.retried = True
        elif line.startswith("ERROR:"):
            r.error = line[len("ERROR:"):].strip()
            if "verification code" in r.error:
                r.needs_code = True
    return runs


def next_scheduled(now: dt.datetime) -> dt.datetime:
    for day in range(2):
        d = now.date() + dt.timedelta(days=day)
        for h, m in SCHEDULE:
            t = dt.datetime.combine(d, dt.time(h, m))
            if t > now:
                return t
    raise AssertionError("unreachable")


def published_at(url: str) -> str:
    try:
        with urllib.request.urlopen(url, timeout=10) as r:
            return r.read().decode().strip()
    except Exception as e:  # noqa: BLE001 - informational only
        return f"(couldn't read {url}: {e})"


def report(days: int, last_sync_url: str | None, now: dt.datetime | None = None,
           log_text: str | None = None) -> str:
    now = now or dt.datetime.now()
    if log_text is None:
        if not LOG.exists():
            return f"No log yet at {LOG} (the schedule hasn't run)."
        log_text = LOG.read_text(errors="replace")
    since = now - dt.timedelta(days=days)
    runs = [r for r in parse_log(log_text) if r.started >= since]
    out = [f"Scheduled runs, last {days} days ({len(runs)} run{'' if len(runs) == 1 else 's'}):"]
    ok = sum(r.published for r in runs)
    retried = sum(r.published and r.retried for r in runs)
    skipped = sum(r.skipped for r in runs)
    failed = [r for r in runs if not r.published and not r.skipped]
    out.append(f"  {ok} published ({retried} needed a retry), {len(failed)} failed"
               + (f", {skipped} skipped (Mac offline)" if skipped else ""))
    for r in runs[-12:]:
        mark = "✓" if r.published else "–" if r.skipped else "✗"
        out.append(f"  {mark} {r.started:%a %b %d %H:%M}  {r.result}")
    if len(runs) > 12:
        out.insert(2, f"  (showing the most recent 12)")
    if failed:
        out.append(f"Most recent failure: {failed[-1].started:%a %b %d %H:%M}: {failed[-1].result}")
        if failed[-1].needs_code and failed[-1] is runs[-1]:
            out.append("  -> In Terminal: ./run_sync.sh --check-signin  (enter the texted code once)")
    if last_sync_url:
        out.append(f"Feeds last published: {published_at(last_sync_url)}")
    out.append(f"Next scheduled run: {next_scheduled(now):%a %b %d %H:%M} "
               "(runs on wake if the Mac is asleep)")
    return "\n".join(out)
