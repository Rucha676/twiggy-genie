# Deployment guide (Render free web service + Neon free Postgres)

Why this stack (limits checked against the providers' docs in December 2026):
- **Neon free Postgres**: no expiry, 1 GB storage, compute sleeps after 5 min idle and wakes in a few hundred ms.
  (Render's own free Postgres expires after 30 days, which is before the 31 Jan requirement, so we do not use it.)
- **Render free web service**: sleeps after 15 min without traffic and needs about 1 minute to wake. 750 free
  instance hours per month covers one always-on service. A free pinger (step 5) keeps it awake.

The official dataset is **never** uploaded to GitHub or into the image. You seed the database from your laptop.

## 1. Create the Neon database
1. Sign up at neon.com, create a project (pick the region closest to Render's Singapore region if offered).
2. In the connection details, copy the **direct (non-pooled)** connection string. Keep it private.

## 2. Create the tables and load the catalogue (from your laptop, PowerShell, repo root)
```powershell
$env:DATABASE_URL = "PASTE-THE-NEON-STRING-HERE"   # lives only in this PowerShell window
.\.venv\Scripts\python -m alembic upgrade head
.\.venv\Scripts\python -m app.seed
```
Expected last line: `restaurants, dishes, allergen rows: (120, 3000, 3133)`. Close the window afterwards.

## 3. Create the Render service
1. Push the repo to GitHub. In Render: New > Blueprint > select the repo (it reads `render.yaml`).
2. When asked, paste `DATABASE_URL` (the same Neon string) and `GEMINI_API_KEY`. Render stores them as secrets.
3. Wait for the build. Note the URL, e.g. `https://twiggy-genie.onrender.com`.
`RENDER_EXTERNAL_HOSTNAME` is set by Render and is automatically allowed by the MCP host check.
For a custom domain also set `PUBLIC_HOSTNAME`.

## 4. Verify the live deployment (laptop)
```powershell
.\.venv\Scripts\python -m scripts.deploy_smoke --base-url https://YOUR-SERVICE.onrender.com --full
```
Expect `ALL CHECKS PASSED`. The first request may take about a minute while the service wakes.

## 5. Keep it awake until 31 January
Create a free monitor (UptimeRobot or cron-job.org) that requests `https://YOUR-SERVICE.onrender.com/health`
every 10 minutes. `/health` does not touch the database, so Neon can still sleep.

## 6. Checklist until 31 January
- Do not delete the Render service or Neon project. Do not rotate `GEMINI_API_KEY` without updating Render.
- Render may restart a free service at any time; the app recovers by itself (migrations are idempotent).
- Re-run the smoke test after every deploy and once a week.
- If the free tier proves unreliable, a paid always-on Render instance removes sleeping. Check current pricing first;
  this costs money, so decide deliberately.
