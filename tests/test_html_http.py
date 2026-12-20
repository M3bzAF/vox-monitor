"""Raw HTML and HTTP transport regression tests; no live traffic or email."""
from datetime import date, timedelta, timezone
from html import escape
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import monitor as m
from vox_html import extract_snapshot

TODAY = date(2026, 12, 20)
D23 = date(2026, 12, 23)
D24 = date(2026, 12, 24)
D25 = date(2026, 12, 25)


def fixture(selected=TODAY, eligible=False, active=True):
    dates = [TODAY, D23] + ([D24] if eligible else [])
    calendar = []
    for d in dates:
        label = "Today" if d == TODAY else m.pretty(d, False)
        calendar.append(
            f"<li><span>{label}</span></li>" if d == selected
            else f'<li><a href="{escape(m.date_url(d), quote=True)}">{label}</a></li>'
        )
    active_link = ('<a class="action showtime" href="/booking/0047-281544">12:00pm </a>'
                   if active else '<span class="action showtime unavailable">12:00pm</span>')
    other_link = ('<a class="action showtime" href="https://egy.voxcinemas.com/booking/0028-568213">7:00pm</a>'
                  if active else '<span class="action showtime unavailable">7:00pm</span>')
    return f"""<!DOCTYPE html>
    <html><head><title>Compare Film Times | VOX Cinemas Egypt</title>
    <meta charset="utf-8"><link href="/css/styles.css" rel="stylesheet">
    <script>let x = '<article data-slug="fake">';</script></head><body>
    <h1>VIEW TIMES AND BOOK</h1>
    <div class="scroll"><div class="viewport"><ol>
       {"".join(calendar)}
    </ol></div></div>
    <a href="{escape(m.date_url(D25), quote=True)}">Unrelated link</a>
    <article class="movie-compare" data-slug="{m.MOVIE}">
      <aside class="movie-hero"><img src="/movie.jpg" alt=""><h2>Avengers</h2></aside>
      <div class="dates">
        <h3 class="highlight">City Centre Almaza</h3>
        <ol class="showtimes"><li><strong>4DX</strong><ol>
          <li>{active_link}</li>
          <li><span class="action showtime unavailable">9:00pm</span></li>
          <li><a class="showtime disabled" href="/booking/0047-999">10:00pm</a></li>
        </ol></li></ol>
        <h3 class="highlight">Mall of Egypt</h3>
        <ol class="showtimes"><li><strong>Standard</strong><ol>
          <li>{other_link}</li>
          <li><a class="showtime" aria-disabled="true" href="/booking/0028-990">10:30pm</a></li>
        </ol></li></ol>
      </div>
    </article>
    <article class="movie-compare" data-slug="different-film">
      <div><h3>Mall of Egypt</h3><ol><li><a class="showtime" href="/booking/other-film">1:00pm</a></li></ol></div>
    </article>
    </body></html>"""


class HTMLTransportTests(unittest.TestCase):
    def test_calendar_entities_and_only_filtered_dates(self):
        snap = extract_snapshot(fixture(eligible=True), m.MOVIE)
        self.assertEqual(m.parse_calendar(snap, TODAY), (TODAY, [TODAY, D23, D24]))

    def test_separate_cinema_and_disabled_buttons(self):
        snap = extract_snapshot(fixture(D24, eligible=True), m.MOVIE)
        self.assertEqual(m.parse_calendar(snap, TODAY)[0], D24)
        self.assertEqual(m.active_showtimes(snap),
                         {"City Centre Almaza": ["12:00pm"], "Mall of Egypt": ["7:00pm"]})

    def test_unavailable_times_not_alerted(self):
        self.assertEqual(m.active_showtimes(extract_snapshot(fixture(active=False), m.MOVIE)), {})

    def test_access_denied_page_has_no_calendar(self):
        snap = extract_snapshot("<html><title>Access denied</title><body>Denied</body></html>", m.MOVIE)
        with self.assertRaises(m.MonitorError):
            m.parse_calendar(snap, TODAY)

    @staticmethod
    def fake_curl(html, code="200", rc=0):
        def run(args, **_kwargs):
            assert "--http1.1" in args
            assert "--location" not in args
            body_path = Path(args[args.index("--output") + 1])
            body_path.write_text(html, encoding="utf-8")
            return subprocess.CompletedProcess(args, rc, f"{code}\t1.1\t0.35", "connection failure" if rc else "")
        return run

    def test_curl_parser_success(self):
        with patch.object(m.subprocess, "run", side_effect=self.fake_curl(fixture(eligible=True))):
            snap = m.HTTPFetcher()(m.BASE_URL)
        self.assertEqual(m.parse_calendar(snap, TODAY)[1][-1], D24)

    def test_curl_403_no_false_alert(self):
        with patch.object(m.subprocess, "run", side_effect=self.fake_curl(fixture(), code="403")):
            with self.assertRaisesRegex(m.MonitorError, "HTTP 403"):
                m.HTTPFetcher()(m.BASE_URL)

    def test_curl_200_challenge_rejected(self):
        html = fixture().replace("Compare Film Times | VOX Cinemas Egypt", "Access denied")
        with patch.object(m.subprocess, "run", side_effect=self.fake_curl(html)):
            with self.assertRaisesRegex(m.MonitorError, "access-denial"):
                m.HTTPFetcher()(m.BASE_URL)

    def test_curl_timeout_no_false_alert(self):
        with patch.object(m.subprocess, "run", side_effect=subprocess.TimeoutExpired("curl", 30)):
            with self.assertRaisesRegex(m.MonitorError, "exceeded"):
                m.HTTPFetcher()(m.BASE_URL)

    def test_failed_curl_no_false_alert(self):
        with patch.object(m.subprocess, "run", side_effect=self.fake_curl(fixture(), code="000", rc=28)):
            with self.assertRaisesRegex(m.MonitorError, "curl failed"):
                m.HTTPFetcher()(m.BASE_URL)

    def test_end_to_end_raw_html_and_duplicate_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state.json"
            state.write_text('{"notified_dates": []}', encoding="utf-8")
            sent = []

            def fetch(url):
                selected = TODAY if url == m.BASE_URL else D24
                return extract_snapshot(fixture(selected, eligible=True), m.MOVIE)

            with patch.object(m, "ZoneInfo", return_value=timezone(timedelta(hours=2))):
                m.monitor(fetch, lambda *a: sent.append(a), TODAY, state)
                m.monitor(fetch, lambda *a: sent.append(a), TODAY, state)
            self.assertEqual(len(sent), 1)
            self.assertIn("Thu 24 Dec 2026", sent[0][0])
            self.assertEqual(m.load_state(state), {D24})


if __name__ == "__main__":
    unittest.main()
