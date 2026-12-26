# Project plan and acceptance

Architecture: browser HTML/CSS/JS → Flask/Gunicorn on Render → Neon PostgreSQL. Server ML: scikit-learn + NumPy, per location contextual Isolation Forest. Real sensor data and simulated data isolated via room source. No Node/React/Vite or local SQLite.

Initial implementation scope: database schema + seed; Flask auth/API; historical evaluation and sensitivity; interactive CSS 3D visualization; all ten screens; browser simulator; device API and CSV import; persistence and reporting; cloud deploy manifests and CI. Source design is Template E, dark midnight with violet/cyan/mint and rose alerts. Spatial layout is illustrative.

Schema: eg_rooms, eg_readings (unique room+timestamp), eg_alerts (unique reading), eg_settings, eg_models, eg_evaluation. Seed transaction and advisory lock; simulator advances under settings row lock; device ingestion checks chronological readings under same lock. Model pickle is internal trusted DB data; no public upload. Configuration changes apply to future readings; reports retain original test evaluation.

Review acceptance: successful GitHub CI, health check, login, 3D selection and rotation, real anomaly detection on injected test, durable settings and alert review after redeploy, correct source labels, reproducible model evaluation. Record a five-minute demonstration. Real UCI evaluation is optional and must be separately executed before quoting. For project report: replace older FastAPI/React/SQLite references with current stack, cite measured results from latest deployment, explain synthetic limitations and guard, include actual screenshots and distinguish demo data from hardware. IEEE paper and faculty PPT are not included in this code release.

Future work: verified UCI result, ablation study, more realistic injected and natural anomalies, calibrated time-series gap treatment, LSTM comparison only if feasible, real IoT safety-supervised validation, per-device authentication, rate limiting, multi-user roles, campus mapping, server PDF/email alerts, migrations and production backups.

## Upgrade programme
Five cumulative commits and acceptance gates are specified in RELEASE_ROADMAP.md. Commit 1 adds PWA installation, synchronized state and the official UCI sample. Later scope remains planned.
