# Invest360 — Unified Multi-Broker Investment Intelligence Platform

Invest360 is a full-stack web application that consolidates holdings, transactions, analytics, profit & loss, duplicate exposure detection, goal tracking, what-if simulation, and PDF/Excel reporting across multiple Indian stockbroking platforms (**Zerodha Kite**, **Upstox**, **Groww**, and CSV/Excel broker statements).

> **Read-only guarantee:** Invest360 is strictly an investment tracking, analysis, and decision-support platform. It never asks for or stores broker passwords, MPINs, or TOTP secrets, and never exposes or calls order placement, modification, or cancellation endpoints.

---

## Architecture & Tech Stack

- **Frontend:** Semantic HTML5, CSS3 (design tokens, Light/Dark/System themes, CSS Grid & Flexbox, mobile bottom tab bar), and Vanilla JavaScript (ES6+ modules, `fetch()` with JWT, Chart.js, TradingView Lightweight Charts, Lucide icons). Zero frontend frameworks or build steps.
- **Backend:** Python, Django 5, Django REST Framework, `djangorestframework-simplejwt`, Fernet token encryption (`cryptography`).
- **Database:** **Supabase PostgreSQL** via `DATABASE_URL` + `psycopg` (with SSL enabled). Falls back to SQLite when `DATABASE_URL` is unset for local testing.
- **Data Processing & Exports:** Pandas (`pandas`), OpenPyXL (`openpyxl`) for Excel `.xlsx`, ReportLab (`reportlab`) for PDF reports.

---

## Quick Start

### 1. Create `.env` from `.env.example`

```bash
cp .env.example .env
```

Generate a Fernet encryption key for broker OAuth tokens at rest:

```bash
backend\.venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Paste that value into `BROKER_TOKEN_ENCRYPTION_KEY` in `.env`.

### 2. Connect Supabase PostgreSQL

1. Create a project in [Supabase](https://supabase.com/).
2. Go to **Project Settings → Database → Connection string → URI** (Transaction or Session pooler).
3. Set `DATABASE_URL` in `.env`:
   ```env
   DATABASE_URL=postgresql://postgres.<project-ref>:<your-db-password>@aws-0-ap-south-1.pooler.supabase.com:6543/postgres?sslmode=require
   DB_SSL_REQUIRE=True
   ```

### 3. Install Dependencies & Apply Migrations

```powershell
cd backend
..\backend\.venv\Scripts\python.exe -m pip install -r requirements.txt
..\backend\.venv\Scripts\python.exe manage.py migrate
```

### 4. Run the Application

```powershell
..\backend\.venv\Scripts\python.exe manage.py runserver 127.0.0.1:8000
```

Open `http://127.0.0.1:8000/` in your browser. Django serves both the `/api/*` endpoints and the plain HTML/CSS/JS `/frontend` pages from the same origin so broker OAuth callbacks work seamlessly.

---

## Broker Developer Setup (Official Read-Only OAuth)

Never share or embed broker API secrets in frontend JavaScript. All credentials live in `.env` on the backend.

### 1. Zerodha Kite Connect
1. Sign in to the [Kite Connect Developer Portal](https://developers.kite.trade/) and create an app.
2. Set the **Redirect URL** to:
   ```
   http://127.0.0.1:8000/api/brokers/zerodha/callback/
   ```
   *(Update the domain to HTTPS in production.)*
3. Copy your `API Key` and `API Secret` into `.env`:
   ```env
   ZERODHA_API_KEY=your_kite_api_key
   ZERODHA_API_SECRET=your_kite_api_secret
   ZERODHA_REDIRECT_URI=http://127.0.0.1:8000/api/brokers/zerodha/callback/
   ```
4. **Notes:** Kite Connect access tokens expire daily at **06:00 AM IST**. Invest360 detects expiry automatically and displays a **Reconnect** button on the account card. If you register a static IP for Kite Connect API permissions, whitelist your server's outbound static IP in the Kite developer console.

### 2. Upstox Developer API (OAuth 2.0)
1. Open the [Upstox Developer Console](https://account.upstox.com/developer/apps) and create a new app.
2. Register the **Redirect URI**:
   ```
   http://127.0.0.1:8000/api/brokers/upstox/callback/
   ```
3. Set `.env` variables:
   ```env
   UPSTOX_CLIENT_ID=your_upstox_client_id
   UPSTOX_CLIENT_SECRET=your_upstox_client_secret
   UPSTOX_REDIRECT_URI=http://127.0.0.1:8000/api/brokers/upstox/callback/
   ```
4. **Notes:** Upstox tokens expire daily (~03:30 AM IST). Invest360 marks expired sessions clearly and supports one-click OAuth reconnection.

### 3. Groww Trade API
1. Enable API access in your Groww account / developer dashboard and generate your API Key & Secret.
2. Register your server's static IP if required by Groww's Trade API security settings, and set the callback URL:
   ```
   http://127.0.0.1:8000/api/brokers/groww/callback/
   ```
3. Set `.env` variables:
   ```env
   GROWW_API_KEY=your_groww_api_key
   GROWW_API_SECRET=your_groww_api_secret
   GROWW_REDIRECT_URI=http://127.0.0.1:8000/api/brokers/groww/callback/
   ```
4. **Notes:** Groww tokens expire daily at **06:00 AM IST**.

### 4. Multi-User OAuth vs Bring-Your-Own-Key (BYOK) Restrictions
- **Platform Mode (Zerodha / Upstox public apps):** A single app API Key/Secret in `.env` lets each Invest360 user sign in on the broker's OAuth page and receive their own encrypted access token.
- **Bring-Your-Own-Key Mode (Settings → My Broker API Keys):** Some brokers restrict shared apps (for example, personal Kite Connect apps are tied to one developer client ID, and Groww Trade API keys are generated per Groww account). `GROWW_ALLOW_SHARED_PLATFORM_KEY` defaults to `False` so one user's Groww key is never shared across other Invest360 accounts; each user saves their own encrypted API Key & Secret in **Settings**.

### 5. Scheduled Sync & Daily AMFI NAV Refresh
Run scheduled synchronization and daily AMFI Mutual Fund NAV refresh via cron / Task Scheduler:

```powershell
backend\.venv\Scripts\python.exe backend\manage.py sync_brokers
backend\.venv\Scripts\python.exe backend\manage.py refresh_amfi_nav
```

---

## Learn, Practice & Strategy Lab

- **Adding Videos to Lessons:** Upload the finished video to YouTube as **Unlisted**, copy the video ID, open `/content/lessons/<id>.json`, set `video.enabled: true`, `provider: "youtube"`, paste `youtubeId`, `durationSec`, `aiGenerated`, and `transcript`, then deploy (no code changes needed).
- **Fact-Checking Lessons:** Review each file in `/content/lessons/*.json` and change `"reviewed": false` to `"reviewed": true` after verifying content.
- **Adding Historical Data:** Place OHLCV CSV files (`date,open,high,low,close,volume`, `YYYY-MM-DD`) in `/data/historical/<SYMBOL>.csv` and register them in `/data/historical/symbols.json`. Supply real historical data from a source whose licence allows this use.
- **Enabling Broker Quotes Later:** `BrokerQuoteProvider` in `backend/apps/lab/price_provider.py` is stubbed behind `ENABLE_BROKER_QUOTES=False` for future per-user quote integration.

---

## Testing

All test fixtures and mocked broker HTTP tests live strictly inside `backend/tests/`:

```powershell
backend\.venv\Scripts\python.exe backend\manage.py test tests
```
