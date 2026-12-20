# VOX booking monitor — Direct HTTP version

This is the HTTP/1.1 upgrade for the existing VOX GitHub Actions repository.
The GitHub diagnostics on 20 Dec 2026 returned HTTP 200 using curl over HTTP/1.1,
with the first response byte in 0.342 seconds and complete HTML in 0.357 seconds.
The Chromium-based approach failed, so the monitor now uses that successful
direct public HTTP request and a standard-library HTML parser.

## Update an existing repository

Before updating, set the repository variable MONITOR_ENABLED to false if you
previously enabled scheduled monitoring. Extract the update ZIP over the root of
your existing repository, preserving folder paths. It contains:

- monitor.py: updated HTTP/1.1 transport
- vox_html.py: raw HTML extraction
- .github/workflows/monitor.yml: scheduled workflow without Playwright setup
- requirements.txt: Windows time zone dependency only
- tests/test_html_http.py: additional raw HTML/HTTP regression tests
- README.md: this updated documentation

Keep your existing data/notified_dates.json, Gmail secrets, original tests,
.gitignore, and the diagnostic workflow. The update intentionally does not
contain or reset alert history. extract.js and tests/test_extract.cjs can remain
in the repo as historical files; the HTTP monitor does not use them.

If using Git locally, run git pull before copying the new files, then:

    git add monitor.py vox_html.py .github/workflows/monitor.yml requirements.txt tests/test_html_http.py README.md
    git commit -m "Use verified HTTP/1.1 transport for VOX monitoring"
    git push

If you do not have a local checkout, clone the existing repo first (do not
create a new repo), then extract the patch into that folder. Alternatively,
edit/add the six files at the exact paths above using GitHub's web interface.

## What it monitors

- Film: Avengers: Doomsday (Infinity Vision)
- Cinemas: City Centre Almaza and Mall of Egypt
- Eligible date: strictly after Wed 23 December 2026
- Schedule: five minutes, at :02, :07, :12, etc., in GitHub's cloud
- Gmail: alerts only once per eligible date when a live booking link exists

For each newly listed date, the monitor requests the date-specific VOX page,
verifies the actual selected date, and checks clickable booking links belonging
to the requested movie and cinemas. An unavailable date is rechecked, not
alerted. A new cinema's showtime for an already-alerted date is not a new date.
A clickable link does not guarantee free seats; the monitor never buys tickets.

## Verify the upgrade before enabling the schedule

1. In your GitHub repo's Actions tab, select VOX booking monitor (not VOX
   connection diagnostics).
2. Run the workflow with mode **connection-test**. In the "Run monitor or selected
   test" step, you should see:
   - Fetching via HTTP/1.1
   - VOX HTTP 200; protocol 1.1
   - Calendar dates
   - Date-specific page verified (when another date is linked)
   - CONNECTION TEST PASSED
3. If the test fails, copy the exact log of that step. The direct fetch is
   confirmed accessible by the diagnostic, but the new parser must still be
   verified against the actual current VOX HTML and date-specific pages.
4. Configure Gmail secrets if you haven't already:
   Settings > Secrets and variables > Actions > Secrets, add GMAIL_ADDRESS and
   GMAIL_APP_PASSWORD. The Gmail app password requires Google's 2-Step
   Verification. Add ALERT_EMAIL only if you want the recipient to differ
   from the sender. Do not enter credentials into code or commit them.
   https://support.google.com/accounts/answer/185833
5. Run mode **email-test** and confirm the email arrives. No booking alert is
   implied by the test.
6. In Settings > Secrets and variables > Actions > Variables, create/set
   MONITOR_ENABLED to true. The next scheduled run should automatically check.
   You may also run mode **monitor** immediately for a real check.
7. Verify another scheduled run succeeds. Disable other VOX monitors if you
   created any previously.

## Notes

- This version uses curl (included on GitHub-hosted Ubuntu runners) and Python's
  standard library. There is no Playwright/browser installation or third-party
  parsing dependency on the GitHub runner.
- GitHub's five-minute schedule is best-effort and may be delayed. Public
  repositories on standard runners are free; private repositories have
  compute quotas and may incur charges if paid overages are enabled. The
  repository's alert dates and logs may be public if the repository is public.
- A non-200 response, timeout, incomplete response, or unexpected calendar
  markup produces a visible failure instead of a false booking notification.
  The monitor does not attempt to bypass access restrictions.
- When Gmail accepts an alert, the date is recorded in data/notified_dates.json
  and committed by the workflow. The workflow needs contents: write for this.
  Branch protections or a failed state push can cause duplicate notifications;
  check the run if persistence fails.
- Stop monitoring by setting MONITOR_ENABLED=false or disabling the workflow
  from the Actions tab. Revoke the dedicated app password when not needed.
- The included offline tests cover raw HTML parsing, selected date validation,
  booking anchors, denied responses, timeouts, SMTP failure and duplicate
  prevention. They are not a substitute for the live connection and email tests.

## Local testing (optional)

Use Python 3.12 and curl. On Windows, run python -m pip install -r requirements.txt
to install the Cairo time zone data; Linux normally includes it already.

    python -m unittest discover -s tests -v
    python monitor.py --mode connection-test

No PC needs to remain running after the GitHub schedule is enabled.
