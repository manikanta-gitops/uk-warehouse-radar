# UK Warehouse Radar

Find warehouse, picking, packing, mail sorting, parcel handling and production jobs around Leicester and Coventry. Both full-time and part-time listings are included. The monitor sends links for manual review. It does not submit applications.

## Repository visibility

A public repo exposes Actions logs, job preferences and the state.json delivery history. Use a private repository if you want to keep these private. Store tokens only in Actions secrets.

## First run

1. Open Actions → UK Warehouse Radar → Run workflow. Choose preview. Open the run summary and inspect all sources. This checks current listings without writing history or sending messages.
2. Create a dedicated Telegram bot through @BotFather using /newbot. Open its chat and tap Start, then send Hello. To find the chat ID privately in Windows PowerShell, run the following lines separately. The token stays on your machine. Use a fresh bot without a webhook. If the result is empty, send another message and retry.

```powershell
$token = Read-Host 'Telegram bot token' -AsSecureString
$value = [System.Net.NetworkCredential]::new('', $token).Password
(Invoke-RestMethod -Uri "https://api.telegram.org/bot$value/getUpdates").result.message.chat | Select-Object id,type
Remove-Variable value,token
```

3. In Settings → Secrets and variables → Actions → Secrets, create TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID. Never commit credentials. Use the private chat ID. Run test to send one test message.
4. Run monitor manually. Telegram sends unseen matches and changes only for postings under 24 hours old. Date-only postings qualify only on their UK publication day. The summary keeps dated leads up to seven days old. Unknown dates, future dates, closed posts and failed detail requests are excluded. The monitor uses employer status, expiry and closure text when available. A role can fill before an employer updates the feed. Wait for Save delivery history to succeed and confirm state.json appears on the default branch. Repeat monitor. Unchanged matches should be silent.
5. Monitoring starts automatically on schedule and when the workflow file changes on main. Set the Actions variable JOBS_ENABLED to false to pause automatic runs, and delete it or set true to resume. The schedule checks at minutes 03 and 33 UTC each hour. A disabled schedule skips the scan job. Manual runs work independently.

GitHub can delay or skip scheduled runs. Each execution consumes runner time. A 30-day month has 1,440 scheduled opportunities at this cadence. To opt into five-minute checks, replace the cron expression with '3-59/5 * * * *' only after checking your Actions budget and provider usage limits. That creates 8,640 scheduled opportunities per 30 days. External APIs may impose additional limits. Standard GitHub-hosted Linux runners are sufficient.

## Sources

| Source | Scope |
|---|---|
| DPD, Culina, Sysco GB, Frasers Group | SmartRecruiters active listings, paginated, UK town and title filters. Two successful missing scans followed by a return cause an alert if still within the freshness window. |
| Staffline | First results page for Leicester, Coventry, Rugby, Hinckley, Coalville, Lutterworth, Nuneaton and Daventry. A city may be a transport pickup point. |
| Angard, Royal Mail, GXO, Lidl, Asda, Accept Recruitment, Essential Recruitment | Public sitemap leads. URLs must include both job and location terms. Listings can be stale or missed when URL formats change. |
| The Best Connection, Pertemps | First public results page for Leicester, Coventry, Rugby and Hinckley. Pages without readable cards or a clear empty result are flagged as errors. |
| Blue Arrow | Warehouse operative category, filtered by town. |
| Siamo | First UK listings page filtered to local towns and roles. |
| Reed | Optional REED_API_KEY from https://www.reed.co.uk/developers/jobseeker |
| Adzuna | Optional ADZUNA_APP_ID and ADZUNA_APP_KEY from https://developer.adzuna.com/ |

Optional APIs each make eight searches per scan, using only the first page per query. Confirm your plan allows this volume before enabling. They may include duplicate agencies, and the local filter still applies. No dedicated Amazon monitor is included. Other employers such as DHL may appear via agencies. No direct integration is claimed for them. Only run where permitted by the source. No access control bypass is attempted.

## Alert behaviour and maintenance

- Sources run concurrently. After all sources finish, alerts are sorted newest first across employers. Date-only matches follow timed matches. Posted age uses the publisher timestamp, while detection time records the scan. Telegram messages are spaced to avoid bursts. A slow source can delay the end of a scan. There is no guaranteed delivery latency.
- Updates include changes in extracted rate, hours, title or contract and SmartRecruiters revision. Per-source IDs suppress repeats. Cross-site copies can still appear. Search windows and sitemaps do not prove closure, so only the four complete boards track returns.
- Wages are quoted text clues, not guaranteed base pay. Check premiums, shift eligibility, location, weekly hours and closing dates before applying. Detection time is UK local time. Publication dates appear only if supplied.
- Inspect each Actions summary. Failed feeds leave history intact. Three consecutive failures trigger a warning in monitor mode. A successful fetch with zero matches is not proof that a site still exposes every job. Recheck sitemap URLs periodically. A partial failure can leave a green run with warnings.
- state.json holds job IDs, fingerprints, absence counters and failure counts. Keep the repo private. The workflow needs permission to write to the default branch. A failed push or interrupted run can cause repeat notifications. Do not delete state.json unless you want a new initial batch. No application credentials are required.
- Edit PLACES, ROLES and EXCLUDE in radar.py to customise. To work locally, use Python 3.11+ with UK timezone data. Run python3 -m unittest -q and python3 radar.py preview. The preview writes results.md. Use python3 radar.py test and python3 radar.py monitor only with the documented environment variables.
