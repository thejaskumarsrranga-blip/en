# Upgrade v1.2.0 (commit 2/5) — existing Render service

**Already deployed v1.1.0?** Use the same cloned GitHub repository, Render service and Neon database. Back up/branch Neon first. Pull main, overlay the contents of the full replacement ZIP at repository root (including hidden files), then commit and push. Do not create a new Git history, service or database. Startup adds the four meter/rollup/config/audit tables and schema version table; existing records are left intact. No new Render secrets or start command are required. Check Actions → EnergyGuard checks, then Render logs and /health (version 1.2.0).

- Sub-hourly interval and cumulative meter ingestion; only complete IST hours enter hourly monitoring and anomaly detection.
- Idempotent batches (1–100), explicit cumulative reset/gap handling, per-device keys (hashed, rotate/revoke) and heartbeat-derived health.
- CSV preview and 20,000-row/8 MiB import, meter coverage and credential audit UI, optional GitHub Actions replay with dry-run.
- All v1.1.0 fixes, UCI benchmark, responsive dark dashboard and installable PWA are retained. In Chrome/Edge use Install app; iOS Safari Share → Add to Home Screen. Offline mode caches public static assets only.
- Detailed protocols, online replay steps, migration and acceptance: [docs/IOT_API.md](docs/IOT_API.md). Five-release plan: [docs/RELEASE_ROADMAP.md](docs/RELEASE_ROADMAP.md).

# EnergyGuard · Digital Twin Intelligence

VTU BCS586 mini project — Intelligent Electricity Usage Monitoring and Anomaly Detection. Version 1.2.0, commit 2 of five cumulative upgrades. Flask + HTML/CSS/vanilla JS + Neon PostgreSQL. No Node.js build, no local setup, no SQLite. The 3D campus model is an illustrative CSS 3D visualization, not a surveyed building model.

## Deploy online only (GitHub → Render → Neon)

1. Create a **new dedicated Neon project/database** at https://console.neon.tech/. Open Connect, copy the PostgreSQL connection string (direct endpoint recommended for first seed; pooled is also intended to work). Keep its password private. Do not put it in GitHub or chat.
2. Extract the ZIP. Upload the **contents** of `EnergyGuard/` to a new GitHub repository. `app.py`, `db.py`, `requirements.txt`, `render.yaml`, `templates/` and `static/` must be at repository root. Include `.github/`, `.gitignore` and `.python-version`; use GitHub Desktop if browser upload omits hidden files. Commit to `main`.
3. In GitHub **Actions → EnergyGuard checks**, confirm the integration test job is green. It creates a disposable PostgreSQL instance; it does not touch Neon. If red, send the failing step log (redact secrets) before relying on the release.
4. In Render (https://dashboard.render.com/), choose New → Blueprint, connect the GitHub repo, select `main`, then apply. `render.yaml` defines a free Python web service. Supply the requested values:

   | Key | Value |
   | --- | --- |
   | `DATABASE_URL` | Full Neon connection string (includes `sslmode=require` or stronger). |
   | `ADMIN_PASSWORD` | Your own strong password for the website login. |
   | `DEVICE_API_KEY` | A different random secret (only required to use device API; use a random secret even for demo). |
   | `SECRET_KEY` | Blueprint generates this automatically. |

   If you create a **Web Service manually** instead, use Python runtime, repo root, free plan, build command `pip install -r requirements.txt`, start command `python db.py && gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 2 --timeout 120 --access-logfile -`, health check `/health`, auto-deploy On Commit. Set all three secret variables above **and** a separate stable random `SECRET_KEY`; set `PYTHON_VERSION=3.12.12`, `OPENBLAS_NUM_THREADS=1`, `OMP_NUM_THREADS=1`. Keep secrets stable between deploys.
5. The initial start automatically creates the `eg_*` tables, seeds six locations with 8,640 historical readings, fits six models and evaluates them. It uses a single transaction and database advisory lock. Subsequent starts do not reseed or delete data. First initialization can take longer than normal startup; inspect Render logs. Health endpoint returns `{"status":"ok","version":"1.2.0"}` when the database is reachable.
6. Open the Render URL and sign in using `ADMIN_PASSWORD`. There is no username or signup; this is a single-admin mini-project. Render free tier may sleep after inactivity. Open the site before review; retain a backup recording. See https://render.com/docs/deploy-flask and https://render.com/docs/free.

### Online acceptance checklist

- [ ] `/health` responds OK and login accepts configured password.
- [ ] Overview shows six simulated locations and historical charts; rotate/zoom the 3D blocks and select Room 204.
- [ ] Simulation Lab: target Room 204, select 8× or 12×, inject a spike. Observe actual model outcome, then open Overview / Anomaly Center. A spike is scored rather than forcibly marked anomalous.
- [ ] Mark an alert reviewed and add a note; refresh and check it persists.
- [ ] Change tariff in Settings; Analytics and Overview should recalculate estimated cost. Change contamination only if desired and retrain for new readings.
- [ ] Model Center shows measured synthetic evaluation, confusion matrix and contamination sensitivity; CSV exports contain actual stored rows.
- [ ] Register a separate device location and try `docs/example-device.csv` if desired. It is a three-row example, insufficient for training. Select Device / CSV to view it. Do not mix physical readings with simulated room IDs.
- [ ] Trigger a redeploy; verify the reviewed alert, settings and new readings are still present. Do not reset or delete the Neon database.

### Features

Ten screens: Overview, Room intelligence, Live monitoring, Anomaly center, Energy analytics, AI model center, Simulation lab, Dataset & devices, Reports, Settings. Responsive dark theme; CSS perspective/3D selectable room blocks; zoom and rotation; alert status color; actual/expected charts; heatmaps; cost and carbon estimates; profile forecast; CSV exports; browser print-to-PDF report; single-admin session and CSRF for mutating API requests. No third-party frontend CDN or remote fonts required.

Synthetic history is 60 days × 24 hours × 6 locations. Time features/display are Indian Standard Time. Virtual simulation time advances independently of wall clock; automatic simulation runs in the open browser tab and stops on navigation. Initial model training uses the earliest 70% of history; injected labels are held out. Contextual baseline is median per hour/weekend; model features include usage, hour, weekend, deviation, ratio and trailing six readings. Positive anomaly score and configurable ratio guard are both required. High >=5×, medium >=3×, low otherwise. Explanations describe observed excess, not diagnosed causes or model feature attribution. The Z-score baseline is one-sided (high consumption); raw IF uses consumption alone. Model comparison uses 200 trees for contextual and 100 for raw/sensitivity, as documented in `ml.py`.

Actual initial results depend on seed date; do not copy the historical report's F1 or claim real-world accuracy. The generated synthetic test includes large spikes, so near-perfect scores are possible and not evidence of real fault detection. A dedicated optional GitHub Actions workflow downloads official UCI household data and evaluates injected anomalies separately. It must be run and its artifact inspected before citing results. The bundled 1,311-hour UCI reference sample and computed evaluation are now included in data/; the optional full-dataset workflow remains available. No LSTM, email/SMS, physical sensor firmware or real hardware validation in this release. No automatic appliance diagnosis, billing integration, or actual campus mapping. Cost ₹7/kWh and carbon 0.71 kg/kWh are editable illustrative defaults, not verified tariffs/emissions. Forecast is a historical profile, not a trained forecast model. The budget is per selected room and reflects recorded data in its latest month, up to 30 days; no full billing reconciliation. Reports use browser print-to-PDF, not a server-side PDF generator.

### Device integration

See [IoT API & online replay](docs/IOT_API.md) for legacy hourly, interval, cumulative and batch endpoints, signed CSV preview, device key lifecycle and heartbeat. Use a scoped key and an independent registered location for each device. CSV limit is 20,000 rows and 8 MiB. At least 168 completed hourly records are required before training. Partial hours are excluded from hourly analysis. The optional replay workflow can be run entirely from GitHub Actions and is dry-run by default.


### Repository maintenance

The `eg_` table prefix isolates this project; use a dedicated database. No startup DROP/TRUNCATE. Future schema changes require explicit migrations. Never accept untrusted serialized model files or allow untrusted users to write the DB: stored model payloads are internally generated Python pickles, and package upgrades may require deliberate model rebuild/migration. No credentials in ZIP. Keep Render credentials in dashboard; do not send secrets. This version uses a single admin login; no MFA, per-user roles, advanced rate limiting or production security audit. Avoid public sharing of real household data.

### Verification status

Release 2 local checks include ML tests, Flask route tests, deterministic UCI reproduction and JavaScript DOM smoke checks. 15 non-database tests and the 10-view DOM smoke suite passed. Ten database API tests also passed through a temporary embedded PostgreSQL WASM SQL adapter (including migration/rollups/keys/CSV), with COPY simulated by inserts for that check only. The environment cannot launch a socket-based PostgreSQL service or Chromium, so **the actual psycopg/COPY integration, full PostgreSQL CI, visual browser rendering and live Render/Neon are not independently verified here**. The GitHub Actions pipeline tests real PostgreSQL, login, CSRF, idempotent seeding, simulation, alert review, settings, ingestion, import, training, schema migration, complete-hour aggregation, atomic batch retries and credential lifecycle. Verify Actions and Render logs. See `docs/PROJECT_PLAN.md` and `CHANGELOG.md`.
