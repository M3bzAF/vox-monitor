from datetime import date, timedelta, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import monitor as m


TODAY = date(2026, 12, 20)
D21 = date(2026, 12, 21)
D22 = date(2026, 12, 22)
D23 = date(2026, 12, 23)
D24 = date(2026, 12, 24)
D25 = date(2026, 12, 25)
BASE_DATES = [TODAY, D21, D22, D23]


def snap(dates, selected, active=False):
    return {
        "hasHeader": True,
        "calendars": [[
            {"href": None, "selected": "Today" if d == TODAY else ("Tomorrow" if d == D21 else m.pretty(d, False))}
            if d == selected else {"href": m.date_url(d), "selected": None}
            for d in dates
        ]],
        "movieFound": True,
        "shows": [
            {"cinema": "City Centre Almaza", "time": "12:00pm",
             "href": "https://egy.voxcinemas.com/booking/0047-281544", "disabled": not active},
            {"cinema": "Mall of Egypt", "time": "7:00pm",
             "href": "/booking/0028-568364", "disabled": not active},
        ],
    }


class MonitorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.state = Path(self.temp.name) / "state.json"
        self.state.write_text('{"notified_dates": []}', encoding="utf-8")
        self.pages = {}
        self.alerts = []
        # Tests are independent of OS timezone database (Windows may lack tzdata).
        patcher = patch.object(m, "ZoneInfo", return_value=timezone(timedelta(hours=2)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_monitor(self):
        return m.monitor(lambda url: self.pages[url], lambda *a: self.alerts.append(a), TODAY, self.state)

    def test_baseline(self):
        self.pages[m.BASE_URL] = snap(BASE_DATES, TODAY, True)
        self.run_monitor()
        self.assertEqual(self.alerts, [])
        self.assertEqual(m.load_state(self.state), set())

    def test_calendar_lists_new_date_but_no_bookings(self):
        dates = BASE_DATES + [D24]
        self.pages[m.BASE_URL] = snap(dates, TODAY, True)
        self.pages[m.date_url(D24)] = snap(dates, D24)
        self.run_monitor()
        self.assertEqual(self.alerts, [])

    def test_alert_and_dedupe(self):
        dates = BASE_DATES + [D24]
        self.pages[m.BASE_URL] = snap(dates, TODAY, True)
        self.pages[m.date_url(D24)] = snap(dates, D24, True)
        self.run_monitor()
        self.assertEqual(len(self.alerts), 1)
        self.assertIn("Thu 24 Dec 2026", self.alerts[0][0])
        self.assertIn("Mall of Egypt: 7:00pm", self.alerts[0][1])
        self.assertEqual(m.load_state(self.state), {D24})
        self.run_monitor()
        self.assertEqual(len(self.alerts), 1)

    def test_multiple_dates_grouped(self):
        dates = BASE_DATES + [D24, D25]
        self.pages[m.BASE_URL] = snap(dates, TODAY)
        for d in (D24, D25):
            self.pages[m.date_url(d)] = snap(dates, d, True)
        self.run_monitor()
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(m.load_state(self.state), {D24, D25})
        self.assertIn("Fri 25 Dec 2026", self.alerts[0][0])

    def test_wrong_date(self):
        dates = BASE_DATES + [D24]
        self.pages[m.BASE_URL] = snap(dates, TODAY)
        self.pages[m.date_url(D24)] = snap(dates, TODAY, True)
        with self.assertRaises(m.MonitorError):
            self.run_monitor()
        self.assertEqual(self.alerts, [])

    def test_failed_delivery_preserves_state(self):
        dates = BASE_DATES + [D24]
        self.pages[m.BASE_URL] = snap(dates, TODAY)
        self.pages[m.date_url(D24)] = snap(dates, D24, True)
        def failed_send(*_):
            raise m.MonitorError("SMTP connection failed")
        with self.assertRaises(m.MonitorError):
            m.monitor(lambda url: self.pages[url], failed_send, TODAY, self.state)
        self.assertEqual(m.load_state(self.state), set())

    def test_reject_unrelated_href_and_disabled_booking(self):
        self.assertIsNone(m.parse_date_href(m.date_url(D24).replace(m.MOVIE, "other-movie")))
        no_movie = snap(BASE_DATES, TODAY, True)
        no_movie["movieFound"] = False
        self.assertEqual(m.active_showtimes(no_movie), {})
        self.assertEqual(m.active_showtimes(snap(BASE_DATES, TODAY, False)), {})
        bad = snap(BASE_DATES, TODAY, True)
        bad["shows"][0]["href"] = "https://different.example/booking/123"
        self.assertNotIn("City Centre Almaza", m.active_showtimes(bad))

    def test_selected_today_can_be_eligible(self):
        d = D24
        self.pages[m.BASE_URL] = snap([d], d, True)
        self.pages[m.BASE_URL]["calendars"] = [[{"href": None, "selected": "Today"}]]
        m.monitor(lambda url: self.pages[url], lambda *a: self.alerts.append(a), d, self.state)
        self.assertEqual(m.load_state(self.state), {d})

    def test_calendar_unrecognized(self):
        self.pages[m.BASE_URL] = {"calendars": []}
        with self.assertRaises(m.MonitorError):
            self.run_monitor()
        self.assertFalse(self.alerts)

    def test_connection_test_no_state_or_mail(self):
        self.pages[m.BASE_URL] = snap(BASE_DATES, TODAY)
        self.pages[m.date_url(D21)] = snap(BASE_DATES, D21, True)
        m.connection_test(lambda url: self.pages[url], TODAY)
        self.assertEqual(m.load_state(self.state), set())


if __name__ == "__main__":
    unittest.main()
