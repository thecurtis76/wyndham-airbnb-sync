import datetime as dt
import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).parent.parent))
from feeds import Listing, diff_feeds, parse_blocked, render_ics, summarize_dates, to_ranges  # noqa: E402
import status  # noqa: E402

D = dt.date
GEN = dt.datetime(2026, 12, 9, tzinfo=dt.timezone.utc)


def ics(nights):
    return render_ics(Listing(slug="x", resort="r", labels=[]), to_ranges(sorted(nights)), GEN)


class DiffTests(unittest.TestCase):
    def test_parse_roundtrip(self):
        nights = {D(2026, 12, 10), D(2026, 12, 11), D(2026, 12, 20)}
        self.assertEqual(parse_blocked(ics(nights)), nights)

    def test_diff_open_and_close(self):
        old = ics({D(2026, 12, 10), D(2026, 12, 11)})
        new = ics({D(2026, 12, 11), D(2026, 12, 15)})
        opening, closing = diff_feeds(old, new, D(2026, 12, 9), 30)
        self.assertEqual(opening, [D(2026, 12, 10)])
        self.assertEqual(closing, [D(2026, 12, 15)])

    def test_diff_respects_window(self):
        old, new = ics(set()), ics({D(2027, 6, 1)})
        self.assertEqual(diff_feeds(old, new, D(2026, 12, 9), 30), ([], []))

    def test_summarize(self):
        s = summarize_dates([D(2026, 12, 14), D(2026, 12, 15), D(2026, 12, 16),
                             D(2026, 12, 20), D(2026, 12, 31), D(2027, 1, 1)])
        self.assertEqual(s, "Dec 14–16, Dec 20, Dec 31–Jan 1")


LOG = """=== Thu Nov 12 22:44:27 EST 2026 ===
Signing in to Club Wyndham...
Published to GitHub Pages.
=== Fri Nov 13 07:23:05 EST 2026 ===
ERROR: Sign-in did not complete (at https://x/login, state=login).
=== Fri Nov 13 13:23:05 EST 2026 ===
Sign-in attempt 1 failed (x); retrying...
Published to GitHub Pages.
=== Fri Nov 13 19:23:05 EST 2026 ===
ERROR: Club Wyndham asked for a verification code. In Terminal, run ./run_sync.sh --check-signin
"""


class StatusTests(unittest.TestCase):
    def test_parse(self):
        runs = status.parse_log(LOG)
        self.assertEqual([r.result.split(":")[0] for r in runs],
                         ["published", "FAILED", "published (after retry)", "FAILED"])
        self.assertTrue(runs[-1].needs_code)
        self.assertEqual(runs[1].started, dt.datetime(2026, 11, 13, 7, 23, 5))

    def test_report(self):
        r = status.report(7, None, now=dt.datetime(2026, 11, 14, 9, 0), log_text=LOG)
        self.assertIn("4 runs", r)
        self.assertIn("2 published (1 needed a retry), 2 failed", r)
        self.assertIn("--check-signin", r)
        self.assertIn("Next scheduled run: Sat Nov 14 13:23", r)

    def test_skipped_and_raw_errors(self):
        log = ("=== Thu Dec 17 13:30:11 EST 2026 ===\n"
               "SKIPPED: no internet connection for 10 minutes; the last published feeds stay live.\n"
               "=== Wed Dec 16 13:23:52 EST 2026 ===\n"
               "playwright._impl._errors.TimeoutError: Page.goto: Timeout 30000ms exceeded.\n")
        runs = status.parse_log(log)
        self.assertEqual(runs[0].result, "skipped: Mac was offline")
        self.assertIn("Timeout 30000ms", runs[1].result)
        r = status.report(7, None, now=dt.datetime(2026, 12, 17, 20, 0), log_text=log)
        self.assertIn("0 published (0 needed a retry), 1 failed, 1 skipped (Mac offline)", r)

    def test_next_scheduled_wraps_midnight(self):
        self.assertEqual(status.next_scheduled(dt.datetime(2026, 11, 14, 20, 0)),
                         dt.datetime(2026, 11, 15, 1, 23))


if __name__ == "__main__":
    unittest.main()
