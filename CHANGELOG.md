# Changelog
## 1.2.0 — Commit 2/5: meter intelligence
- Additive schema v2 migration; retain the existing Neon database, records, settings and legacy hourly credentials.
- One-minute-or-longer interval events, complete-hour rollups and cumulative energy adapter with explicit reset/gap handling.
- Atomic, idempotent batch/offline synchronization (up to 100 events), meter receipt audit, scoped key issuance/rotation/revocation and heartbeat status.
- Preview + signed confirmation and bulk import for 20,000 hourly CSV rows / 8 MiB.
- Meter fleet, coverage history, key activity, protocol code examples and optional cloud-only replay workflow.
- Added regression and disposable PostgreSQL integration tests; live deployment and physical hardware acceptance pending.

## 1.1.0 — Commit 1/5: installable web app and reliability
- Installable PWA manifest, icons, safe public-static service worker and offline information page.
- Atomic repeatable-read state, shared reading IDs/timestamps and visible-page refresh across overview/rooms/live/alerts.
- Fixed expected kWh labels, anomaly CSV export with current source/severity/status filter, source hint and API usage docs.
- Bundled licensed 1,311-hour measured UCI reference and reproducible injection benchmark, comparison panel and sample download.
- Preserves existing schema, Neon readings, alerts, model payloads, settings and environment variables.
- Added Flask/ML/reference/PWA and UI regression tests; live acceptance still required.

## 1.0.0 — Initial cloud release candidate
- Flask + Gunicorn, Neon PostgreSQL persistence, GitHub Actions + Render deployment.
- Dark Template E digital twin in CSS 3D, responsive native JS UI, ten screens.
- Six simulated rooms/lab, historical dataset, contextual Isolation Forest, guard, severity, evaluation metrics, sensitivity.
- Simulation, review workflow, settings, CSV import/export, device-ready ingestion, browser print reports.
- Optional UCI evaluation script/workflow; data and results not bundled.
- ML tests and syntax checks executed; Flask/Neon deployment pending verification. No physical hardware tested.
