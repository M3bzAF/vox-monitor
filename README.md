# VOX Cinema Booking Monitor (GitHub Actions)

Personal, unofficial website monitor for Egypt's public VOX booking page. It uses a real headless Chromium browser via Playwright rather than Google Apps Script's HTTP fetch.

## What is monitored

| Setting | Value |
| --- | --- |
| Film | Avengers: Doomsday (Infinity Vision) |
| Cinemas | City Centre Almaza and Mall of Egypt |
| Date cutoff | Strictly after Wednesday, 23 December 2026 |
| Schedule | Every five minutes (UTC cron at :02, :07, :12, etc.) |
| Notification | Gmail; one intended alert per date |
| Hosting | GitHub-hosted Ubuntu runner; your PC can be off |

A new date is alerted only if VOX has a clickable booking link for the selected film at either cinema. The email includes the date, active showtimes and direct date-specific VOX link. Dates found in the same run are grouped. A new session at the other cinema on an already-alerted date does not send a second alert. No booking or purchase is performed.

## 1. Create your GitHub repository

1. Extract the ZIP into a normal folder. Keep the folder structure, especially the hidden-looking **.github/workflows/monitor.yml** file.
2. Sign in at https://github.com/new.
3. Name the repository, e.g. vox-booking-monitor. Choose its visibility yourself.
   - Standard GitHub-hosted runners in public repositories are free. Public repos expose the code, logs, and the list of alerted dates (not Actions secrets). Only use a public repo if you are comfortable with that.
   - Private repos have an included compute allowance. A five-minute workflow has up to 288 runs/day and can consume the allowance quickly; monitor billing and do not enable paid overages unless you want them. GitHub Free has an included allowance of 2,000 minutes/month as of the time of writing.
4. Do not initialize the remote with a README, license or gitignore; this package contains those needed for the project.
5. Open PowerShell in the folder containing monitor.py and run the following commands, replacing YOUR_USERNAME with your GitHub username:

    git init -b main
    git add .
    git commit -m "Add VOX booking monitor"
    git remote add origin https://github.com/YOUR_USERNAME/vox-booking-monitor.git
    git push -u origin main

   If prompted, follow GitHub's normal sign-in flow. If Git asks for your name/email, configure a name and a GitHub-provided noreply commit email before committing. Never paste an access token into the repository.
6. Verify that the GitHub repository displays monitor.py, extract.js, the data folder, and .github/workflows/monitor.yml at the root, NOT inside an additional nested folder.
7. Open **Actions**. If asked to enable workflows for the repository, review and enable them.

## 2. Test live VOX access first (no email credentials required)

1. In Actions, select **VOX booking monitor**.
2. Click **Run workflow**, use branch main (or your default branch), choose **connection-test**, and click **Run workflow** again.
3. Wait for the runner to install Chromium and open the page. Expand **Run monitor or selected test**. Expected output includes the HTTP status, calendar dates, and possibly date-specific booking count, then CONNECTION TEST PASSED.
4. If VOX returns HTTP 403/429, an access-denied page, redirect, or navigation/calendar timeout, it is not confirmed accessible from GitHub's servers. Do not enable the schedule; share the error log for troubleshooting. The script does not bypass website access controls. Loading the site locally does not prove cloud accessibility.

## 3. Configure Gmail securely

The monitor sends messages through Gmail SMTP with TLS. For this small personal tool it uses an app password, not your normal Gmail password. Google recommends OAuth where available; for this version the app password is the simpler setup option.

1. Turn on 2-Step Verification if needed: https://myaccount.google.com/security.
2. Visit https://myaccount.google.com/apppasswords and create a dedicated app password named VOX monitor.
   - App passwords may be unavailable for certain work/school accounts, security-key-only accounts, or accounts enrolled in Advanced Protection. If unavailable, stop and use a supported email delivery integration instead.
3. In the GitHub repository, go to **Settings > Secrets and variables > Actions > Secrets**.
4. Add these New repository secrets:

| Secret name | Value |
| --- | --- |
| GMAIL_ADDRESS | Your sending Gmail address |
| GMAIL_APP_PASSWORD | The 16-character app password, not your usual Gmail password |
| ALERT_EMAIL | Optional: receiving address; omit to receive alerts at GMAIL_ADDRESS |

Do NOT add these values to monitor.py, README.md, a committed .env file, a Git issue, or a public screenshot. Add them directly in GitHub's Secrets UI. Keep write access to this repository limited to trusted users. GitHub masks configured secrets in normal workflow logs, but repository editors may modify workflows to access secrets.

5. Go to Actions > VOX booking monitor > Run workflow.
6. Choose **email-test**. It sends a clearly labeled delivery test without contacting VOX or changing alert history. Check your inbox, including spam.

## 4. Activate 24/7 monitoring

1. After both tests pass, optionally run **monitor** manually once. This is a real check and will send an alert if an eligible date is already bookable.
2. In **Settings > Secrets and variables > Actions > Variables**, click **New repository variable**. Name it MONITOR_ENABLED and set it to true (lowercase). Save.
3. Scheduled monitor jobs may now run every five minutes without your computer. Verify that a scheduled run succeeds in Actions; it may take longer than five minutes for the first event.
4. Disable any old Google Apps Script trigger if you installed one. Only one monitor should send alerts.

GitHub scheduling is best-effort: five minutes is its minimum configured interval, not a guarantee. Runs can be delayed, skipped at high load or disabled after prolonged inactivity in public repositories. Runner outages, billing quotas and site availability can also interrupt checking. Action failures appear in the workflow log; configure GitHub Actions notification preferences if you want failure emails.

## How to stop monitoring

Change MONITOR_ENABLED to false (or delete the repository variable). For a complete stop including skipped cron events, use Actions > VOX booking monitor > Disable workflow. Revoke the dedicated Google app password when you no longer need the monitor.

## Duplicate protection

After Gmail accepts an alert, the script records the date in data/notified_dates.json. GitHub's workflow commits/pushes only that changed file to the default branch using a narrowly scoped workflow token. A run lock prevents overlapping monitor jobs. Do not remove the contents: that would reset alert history.

If an email succeeds but the history write/push fails (for example branch protection, repository edits, or workflow cancellation), another alert may be sent on the next run. Inspect the workflow failure and correct the repository's permission or branch policy. Do not broaden access unnecessarily: the workflow requests only contents: write. A successful run with an unchanged history is normal when there is nothing new.

## Files

- monitor.py — date validation, Playwright navigation, email and state
- extract.js — targeted VOX calendar and active booking-link DOM extraction
- requirements.txt — Python dependencies
- .github/workflows/monitor.yml — scheduled and manual GitHub workflow
- data/notified_dates.json — persistent history of alerted dates
- tests/test_monitor.py — offline tests for monitoring logic
- tests/test_extract.cjs — offline DOM extraction fixture test (optional locally)

You can also run locally with Python 3.12:

    python -m pip install -r requirements.txt
    python -m playwright install chromium
    python -m unittest discover -s tests -v
    python monitor.py --mode connection-test

Use GitHub Secrets for online use. No local computer needs to remain online.

## Verification and limitations

The parser is based on the publicly visible VOX date navigation and showtime links inspected on 19 December 2026. Tests use representative snapshots and cover the December 23 cutoff, confirmed bookable sessions, unbookable sessions, multiple dates, wrong returned date, duplicate notifications, email failure and missing calendar. The actual GitHub-hosted browser and Gmail delivery cannot be confirmed until you run the manual tests. Calendar availability can change immediately; a clickable showtime is not a guarantee of a free seat.

Official documentation:
- Workflow syntax: https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax
- GitHub Actions billing: https://docs.github.com/en/billing/concepts/product-billing/github-actions
- GitHub workflow token: https://docs.github.com/en/actions/security-guides/automatic-token-authentication
- Gmail app passwords: https://support.google.com/accounts/answer/185833
- Playwright CI: https://playwright.dev/python/docs/ci
