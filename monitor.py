"""Monitor VOX Egypt's public showtime calendar via direct HTTPS (curl HTTP/1.1).

Python 3.12; no credentials in source. Example:
    python monitor.py --mode connection-test
    python monitor.py --mode email-test
    python monitor.py --mode monitor
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import smtplib
import ssl
import subprocess
import tempfile
from datetime import date, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit
from zoneinfo import ZoneInfo

from vox_html import extract_snapshot

ROOT = Path(__file__).resolve().parent
STATE_PATH = ROOT / "data" / "notified_dates.json"
BASE_URL = (
    "https://egy.voxcinemas.com/showtimes?c=city-centre-almaza"
    "&c=mall-of-egypt&m=avengers-doomsday-infinity-vision"
)
MOVIE = "avengers-doomsday-infinity-vision"
MOVIE_NAME = "Avengers: Doomsday (Infinity Vision)"
CINEMA_SLUGS = {"city-centre-almaza", "mall-of-egypt"}
CINEMAS = {"city centre almaza": "City Centre Almaza", "mall of egypt": "Mall of Egypt"}
CUTOFF = date(2026, 12, 23)  # Exclusive: 24 December onward.
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
LOG = logging.getLogger("vox")


class MonitorError(Exception):
    """Expected failure: never interpret an error as availability."""


def cairo_today() -> date:
    return datetime.now(ZoneInfo("Africa/Cairo")).date()


def pretty(d: date, include_year: bool = True) -> str:
    label = f"{DAYS[d.weekday()]} {d.day} {MONTHS[d.month - 1]}"
    return f"{label} {d.year}" if include_year else label


def date_url(d: date) -> str:
    return BASE_URL + "&d=" + d.strftime("%Y%m%d")


def parse_date_href(href: str | None) -> date | None:
    if not href:
        return None
    p = urlsplit(urljoin(BASE_URL, href))
    if p.scheme != "https" or p.netloc.lower() != "egy.voxcinemas.com" or p.path != "/showtimes":
        return None
    q = parse_qs(p.query)
    if q.get("m") != [MOVIE] or sorted(q.get("c", [])) != sorted(CINEMA_SLUGS):
        return None
    ds = q.get("d", [])
    if len(ds) != 1 or not re.fullmatch(r"\d{8}", ds[0]):
        return None
    try:
        return datetime.strptime(ds[0], "%Y%m%d").date()
    except ValueError:
        return None


def resolve_selected(label: str, today: date, linked: set[date]) -> date | None:
    norm = " ".join(label.split()).casefold()
    if norm == "today":
        return today
    if norm == "tomorrow":
        return today + timedelta(days=1)
    start = min([today, *linked]) - timedelta(days=1)
    end = max([today, *linked]) + timedelta(days=370)
    candidate = start
    while candidate <= end:
        if pretty(candidate, include_year=False).casefold() == norm:
            return candidate
        candidate += timedelta(days=1)
    return None


def parse_calendar(snapshot: dict, today: date) -> tuple[date, list[date]]:
    """Accept only the observed date calendar and exact film/cinema links."""
    for rows in snapshot.get("calendars", []):
        linked = {d for row in rows if (d := parse_date_href(row.get("href"))) is not None}
        selected_labels = [row["selected"] for row in rows if row.get("selected")]
        if len(selected_labels) != 1:
            continue
        selected = resolve_selected(selected_labels[0], today, linked)
        # Other than today's standalone calendar, require at least one matching date link.
        if selected is None or (not linked and not snapshot.get("hasHeader")):
            continue
        return selected, sorted(linked | {selected})
    raise MonitorError("No recognizable VOX date calendar. The site may be inaccessible or its layout changed.")


def active_showtimes(snapshot: dict) -> dict[str, list[str]]:
    """Only active booking anchors within the target movie and selected cinemas count."""
    if not snapshot.get("movieFound"):
        return {}
    result: dict[str, list[str]] = {}
    for item in snapshot.get("shows", []):
        name = CINEMAS.get(" ".join(item.get("cinema", "").split()).casefold())
        href = item.get("href") or ""
        p = urlsplit(urljoin(BASE_URL, href))
        time = " ".join(item.get("time", "").split())
        if (not name or item.get("disabled") or p.scheme != "https"
                or p.netloc.lower() != "egy.voxcinemas.com"
                or not re.fullmatch(r"/booking/[\w-]+", p.path)
                or not re.fullmatch(r"\d{1,2}:\d{2}\s*(?:am|pm)", time, re.I)):
            continue
        times = result.setdefault(name, [])
        if time not in times:
            times.append(time)
    return result


class HTTPFetcher:
    """Use the exact direct HTTP/1.1 method confirmed by GitHub diagnostics."""

    def __call__(self, url: str) -> dict:
        # Restrict this monitor to the requested public VOX endpoint.
        p = urlsplit(url)
        if p.scheme != "https" or p.netloc.lower() != "egy.voxcinemas.com" or p.path != "/showtimes":
            raise MonitorError("Unexpected VOX URL.")
        LOG.info("Fetching via HTTP/1.1: %s", url)
        with tempfile.TemporaryDirectory() as directory:
            body = Path(directory) / "vox.html"
            args = [
                "curl", "--http1.1", "--silent", "--show-error",
                "--connect-timeout", "10", "--max-time", "25",
                "--max-filesize", "8388608", "--output", str(body),
                "--write-out", "%{http_code}\t%{http_version}\t%{time_total}", url,
            ]
            try:
                proc = subprocess.run(args, text=True, capture_output=True, timeout=30)
            except subprocess.TimeoutExpired as exc:
                raise MonitorError("HTTP request exceeded 30 seconds.") from exc
            except FileNotFoundError as exc:
                raise MonitorError("curl is required and must be available on PATH.") from exc

            fields = proc.stdout.strip().split("\t")
            fields += [""] * (3 - len(fields))
            code, protocol, seconds = fields[:3]
            LOG.info("VOX HTTP %s; protocol %s; total %s seconds", code or "(none)",
                     protocol or "(none)", seconds or "(unknown)")
            if proc.returncode != 0:
                error = proc.stderr.strip()[:400]
                raise MonitorError(f"curl failed (exit {proc.returncode}): {error}")
            if code != "200":
                raise MonitorError(f"VOX returned HTTP {code or '(unknown)'}.")
            if not body.exists():
                raise MonitorError("VOX returned no response body.")
            snapshot = extract_snapshot(body.read_text(encoding="utf-8-sig", errors="replace"), MOVIE)
        LOG.info("VOX page title: %s", snapshot["title"] or "(none)")
        # Never interpret challenge/denial/error pages as booking availability.
        if re.search(r"access denied|request blocked|forbidden|verify (?:that )?you are human|just a moment|captcha",
                     snapshot["title"], re.I):
            raise MonitorError("VOX returned an access-denial or verification page.")
        if not snapshot["calendars"]:
            raise MonitorError("Expected date-calendar markup missing in the direct HTTP response.")
        return snapshot


def load_state(path: Path = STATE_PATH) -> set[date]:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        values = data["notified_dates"]
        if not isinstance(values, list) or not all(isinstance(x, str) for x in values):
            raise ValueError("Expected a list of date strings.")
        return {date.fromisoformat(d) for d in values}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise MonitorError("Alert history is missing or corrupted. Restore data/notified_dates.json before running.") from exc


def save_state(path: Path, notified: set[date]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"notified_dates": [d.isoformat() for d in sorted(notified)]}, indent=2) + "\n",
                   encoding="utf-8")
    tmp.replace(path)


def credentials() -> tuple[str, str, str]:
    sender = os.environ.get("GMAIL_ADDRESS", "").strip()
    password = os.environ.get("GMAIL_APP_PASSWORD", "").replace(" ", "").strip()
    recipient = os.environ.get("ALERT_EMAIL", "").strip() or sender
    if not sender or not password or not recipient:
        raise MonitorError("Set the GMAIL_ADDRESS and GMAIL_APP_PASSWORD GitHub Actions secrets.")
    for addr in (sender, recipient):
        if not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", addr):
            raise MonitorError("A configured email address is not valid.")
    return sender, password, recipient


def send_email(subject: str, body: str) -> None:
    sender, password, recipient = credentials()
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = recipient
    msg["Subject"] = subject
    msg.set_content(body)
    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=25, context=ssl.create_default_context()) as smtp:
            smtp.login(sender, password)
            refused = smtp.send_message(msg)
            if refused:
                raise MonitorError("Gmail rejected the recipient.")
    except (OSError, smtplib.SMTPException) as exc:
        # Avoid writing account information or server authentication text in public CI logs.
        code = getattr(exc, "smtp_code", None)
        raise MonitorError(f"Gmail SMTP failed ({type(exc).__name__}{', SMTP code ' + str(code) if code else ''}). "
                           "Verify app password and Gmail address; no alert history was recorded.") from None


def build_alert(ready: list[tuple[date, dict[str, list[str]]]]) -> tuple[str, str]:
    subject = "VOX booking open: " + ", ".join(pretty(d) for d, _ in ready)
    lines = [f"New bookable date(s) for {MOVIE_NAME}:", ""]
    for d, shows in ready:
        lines.append(pretty(d))
        lines.extend(f"  {cinema}: {', '.join(times)}" for cinema, times in shows.items())
        lines.extend([f"View times and book: {date_url(d)}", ""])
    lines.extend([
        "Detected at " + datetime.now(ZoneInfo("Africa/Cairo")).strftime("%Y-%m-%d %H:%M:%S") + " Cairo time.",
        "A clickable booking link is not a guarantee of remaining seats. No tickets have been purchased."
    ])
    return subject, "\n".join(lines)


def connection_test(fetch, today: date) -> None:
    snap = fetch(BASE_URL)
    selected, dates = parse_calendar(snap, today)
    LOG.info("Calendar: %s", ", ".join(d.isoformat() for d in dates))
    LOG.info("Selected date: %s", selected)
    LOG.info("Dates after cutoff: %s", ", ".join(d.isoformat() for d in dates if d > CUTOFF and d >= today) or "(none)")
    # Verify the date-specific URL and selected-date marker using an actual linked date.
    other = next((d for d in dates if d != selected and d >= today), None)
    if other:
        other_snap = fetch(date_url(other))
        observed, _ = parse_calendar(other_snap, today)
        if observed != other:
            raise MonitorError(f"Requested {other}, but VOX returned {observed}.")
        LOG.info("Date-specific page verified: %s; active booking links: %d", other,
                 sum(len(times) for times in active_showtimes(other_snap).values()))
    LOG.info("CONNECTION TEST PASSED. No email sent; state unchanged.")


def monitor(fetch, send, today: date, state_path: Path = STATE_PATH) -> None:
    notified = load_state(state_path)
    base = fetch(BASE_URL)
    selected, dates = parse_calendar(base, today)
    pending = [d for d in dates if d > CUTOFF and d >= today and d not in notified]
    LOG.info("Calendar: %s", ", ".join(d.isoformat() for d in dates))
    LOG.info("Eligible unnotified dates: %s", ", ".join(d.isoformat() for d in pending) or "(none)")
    ready: list[tuple[date, dict[str, list[str]]]] = []
    failures: list[str] = []
    for d in pending:
        try:
            snap = base if d == selected else fetch(date_url(d))
            shown, _ = parse_calendar(snap, today)
            if shown != d:
                raise MonitorError(f"Requested {d} but received {shown}; refusing to send a false alert.")
            shows = active_showtimes(snap)
            if shows:
                ready.append((d, shows))
            else:
                LOG.info("%s: no active booking anchors yet; will recheck.", d)
        except MonitorError as exc:
            LOG.warning("Unable to confirm %s: %s", d, exc)
            failures.append(str(d))
    if ready:
        send(*build_alert(ready))
        # Record dates only after successful SMTP delivery. No credential or address in state.
        notified.update(d for d, _ in ready)
        save_state(state_path, notified)
        LOG.info("Alert accepted by Gmail for %s", ", ".join(d.isoformat() for d, _ in ready))
    else:
        LOG.info("No new bookable date; no email.")
    if failures:
        raise MonitorError("Some date pages failed verification: " + ", ".join(failures))


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=("connection-test", "email-test", "monitor"), default="connection-test")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        if args.mode == "email-test":
            send_email("VOX monitor — delivery test", "This test confirms Gmail delivery. It does not indicate a new booking date.\n\n" + BASE_URL)
            LOG.info("EMAIL TEST PASSED.")
            return 0
        if args.mode == "monitor":
            credentials()
        today = cairo_today()
        fetch = HTTPFetcher()
        if args.mode == "connection-test":
            connection_test(fetch, today)
        else:
            monitor(fetch, send_email, today)
        return 0
    except MonitorError as exc:
        LOG.error("%s", exc)
        return 1
    except Exception as exc:
        LOG.error("Unexpected %s: %s", type(exc).__name__, exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
