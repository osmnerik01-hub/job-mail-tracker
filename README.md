# Başvuru Radar

**A local job application tracker for LinkedIn emails in your Gmail inbox.**

Başvuru Radar reads LinkedIn job application emails with read-only Gmail access,
extracts the company, position and application stage, and visualizes everything
in a single local dashboard.

- See how many applications were **sent**, **viewed**, moved to **interview**, or
  were **rejected** — all on one screen.
- Follow each application through its full event history.
- Gmail is checked every 60 seconds; the dashboard updates live when new mail arrives.
- All data stays on your machine in SQLite. Gmail access is **read-only**.

## Dashboard

- **KPI cards:** total applications, sent, viewed, interview, rejected, response rate
- **Status distribution:** donut chart
- **Platform distribution:** LinkedIn
- **Last 30 days:** daily application and view trends
- **Applications table:** search, status and platform filters; click a row for its event history
- **Recent activity:** latest events from your inbox

## Quick start

Requirements: **Python 3.10+** (3.13 recommended).

1. Double-click `run.bat`.
2. On first launch, a virtual environment is created, dependencies are installed,
   and `http://127.0.0.1:8000` opens in your browser.
3. To explore the UI immediately, click **Load demo data**.
4. For real data, complete the Gmail setup below and click **Connect Gmail**.

> Demo emails are flagged internally and can be removed with one click from the
> **Demo data** menu. A yellow **Demo data** badge is shown while demo data is loaded.
> Demo data never touches your real Gmail data.

## Gmail API setup (one time)

To connect the app to your own Gmail account, create a free Google Cloud OAuth client:

1. Create a new project in the [Google Cloud Console](https://console.cloud.google.com/projectcreate).
2. Go to **APIs & Services → Library** → **Gmail API** → **Enable**.
3. Open **OAuth consent screen**:
   - User type: **External**
   - Enter an app name, support email and developer email.
   - Add your own Gmail address under **Test users**.
4. Go to **Credentials → Create credentials → OAuth client ID**:
   - Application type: **Desktop app**
   - Create the client and download the JSON file.
5. Rename the downloaded file to **`credentials.json`** and place it in the project root:
   ```
   <project-root>\credentials.json
   ```
6. In the dashboard, click **Connect Gmail**, then grant access on the Google screen.
   The consent screen has a 5-minute timeout; if it expires, restart the flow from
   the dashboard.

After connecting, the app scans the last 90 days of LinkedIn email and processes up
to the **latest 100 new messages per sync**. The first scan may take a few minutes
depending on mailbox size. The local database keeps at most **1,000 emails**; older
records are removed automatically. New mail is checked every 60 seconds and the
dashboard updates live.

### Configuration

Create a `.env` file in the project root to customize settings (copy `.env.example`):

| Variable | Default | Description |
|---|---|---|
| `JMT_CREDENTIALS` | `./credentials.json` | OAuth client file |
| `JMT_DATA_DIR` | `./data` | SQLite database and token directory |
| `JMT_POLL_INTERVAL` | `60` | Polling interval in seconds (minimum 15) |
| `JMT_SYNC_DAYS` | `90` | How many days back to scan |
| `JMT_SCAN_LIMIT` | `100` | Maximum new emails processed per sync |
| `JMT_MAX_EMAILS` | `1000` | Maximum emails retained locally |
| `JMT_HOST` / `JMT_PORT` | `127.0.0.1` / `8000` | Server address |

## How it works

```
Gmail API ──► gmail_client.py ──► parsers/ ──► processor.py ──► SQLite
                                                                    │
                                      analytics.py ◄────────────────┘
                                            │
                                  FastAPI (/api/summary) ──► web dashboard
```

- **Parsing:** The subject is checked first, then the body. Turkish and English
  templates are supported. Statuses: `applied`, `viewed`, `interview`, `rejected`,
  `closed`, `alert`, `other`.
- **Company/position:** Extracted from patterns such as "X şirketindeki Y pozisyonu",
  "X firmasına yaptığınız Y ilanı" and "for Y at X".
- **Grouping:** Events with the same platform + company + position are merged into
  one application. The most advanced status is shown while the full event history
  is retained.
- **Deduplication:** The Gmail message ID is the primary key, so the same email is
  never processed twice.

## Project structure

```
job-mail-tracker/
├─ app/
│  ├─ main.py          FastAPI app, API and live stream
│  ├─ config.py        Settings
│  ├─ db.py            SQLite data layer
│  ├─ gmail_client.py  OAuth2 + Gmail API
│  ├─ sync_service.py  Single sync cycle
│  ├─ processor.py     Email → event → application
│  ├─ analytics.py     Dashboard statistics
│  ├─ seed_demo.py     Demo data
│  └─ parsers/
│     └─ base.py       Status/company/position parser
├─ web/                Dashboard (HTML/CSS/JS)
├─ tests/              Parser and processor tests
├─ run.py              Application launcher
├─ run.bat             One-click Windows launcher
└─ requirements.txt
```

## Commands

```powershell
# Dashboard
.venv\Scripts\python run.py

# Tests
.venv\Scripts\python -m unittest discover -s tests -v

# Demo data
.venv\Scripts\python -m app.seed_demo
.venv\Scripts\python -m app.seed_demo --clear
```

## Adding another platform

1. Add the domain to `TRACKED_DOMAINS` in `app/config.py`.
2. Extend `detect_platform` and, if needed, the status patterns in
   `app/parsers/base.py` for the new platform.
3. Add the platform label to `PLATFORM_LABELS` in `app/analytics.py`.

## Troubleshooting

- **`credentials.json` not found** → Make sure the file is named exactly
  `credentials.json` and sits in the project root.
- **"Error 403: access_denied" / "app is being tested"** → The OAuth app is in
  Testing mode and the Google account you signed in with is not a test user.
  Add the Gmail address used in the browser to **Google Auth Platform → Audience
  → Test users** in the same project as `project_id` in `credentials.json`.
  Refresh tokens expire after 7 days in Testing mode; reconnect from the dashboard
  when that happens.
- **"Access blocked / has not completed verification"** → Add your Gmail address to
  the **Test users** list on the OAuth consent screen.
- **"Connecting…" seems stuck** → The Google consent screen may still be waiting
  for a response (up to 5 minutes). Click **Connect Gmail** again and use
  **Cancel connection** in the opened window to stop the flow immediately, then retry.
- **"Gmail API has not been used in project ... or it is disabled"** → The Gmail API
  is not enabled yet. Open
  `https://console.cloud.google.com/apis/library/gmail.googleapis.com` for the
  project in `credentials.json` and click **Enable**. Wait a few minutes, then click
  **Refresh** in the dashboard.
- **Gmail session expired** → Delete `data/token.json` and connect again.
- **Empty dashboard** → It stays empty when no matching email exists in the last
  90 days or Gmail is not connected. Use demo data to test the UI.
- **Port already in use** → Choose another port in `.env`, for example `JMT_PORT=8010`.

## Privacy

- Gmail scope is limited to `gmail.readonly`.
- Emails, tokens and the database stay on your local disk; no data is sent anywhere else.
- `credentials.json`, `token.json` and the `data/` directory are listed in `.gitignore`.
