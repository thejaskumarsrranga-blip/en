# EnergyGuard 1.2.0 — Meter API & online replay

## Upgrade without losing data

Before pushing to the existing repository, make a Neon backup/branch according to your project's retention options. Keep your existing Render service, database URL, admin password, SECRET_KEY, DEVICE_API_KEY and startup command. Startup applies schema version 2 transactionally under the existing advisory lock. It adds device configuration, meter event receipts, hourly rollups and key audit tables; existing rooms/readings/alerts/models/settings remain unchanged. Old device rooms are initialized in legacy hourly mode. No reseed, schema drop or database reset is needed.

After Actions passes and Render is live, visit `/health`: expect `{"status":"ok","version":"1.2.0"}`. Confirm existing history/model/alert notes and settings remain present. The new code does not require new Render environment variables. If redeploying older code, leave additive tables intact; older code does not enforce scoped keys, so do not roll back while relying on scoped-key revocation for access control.

## Register and manage credentials

Dataset & devices → Register meter. Choose hourly, interval or cumulative; enter a unique uppercase location ID (not an existing simulation room). The one-time key appears in a dialog. Copy it securely; only its SHA-256 digest is persisted. Authenticate each device request over HTTPS with `X-Device-Key: <device key>`. New UI-created locations have their own key; old hourly integrations may continue to use the original Render shared key until explicitly upgraded. Rotate/issue disables the prior key for this device; revoke disables this device's ingestion. Revocation doesn't delete stored data or block authenticated admin CSV import. Mode is immutable; use a separate ID if you change meter protocols.

API administration is protected by the login session and X-CSRF-Token for writes; keys and hashes are not returned from state or health endpoints.

| Method & path | Body / response |
|---|---|
| POST /api/devices | id, name, building, floor, mode, stale_after_minutes, issue_key; device_key is returned once if issued. Missing mode/issue_key preserves original hourly API. |
| GET /api/devices/health | devices array: health, mode, key state, last contact, last CSV import, latest reading/rollup and incomplete hour count. |
| POST /api/devices/ROOM/key | Rotate/issue; returns new device_key once. |
| DELETE /api/devices/ROOM/key | Revoke; returns ok. |
| PUT /api/devices/ROOM/health | stale_after_minutes integer 1–10080. |
| GET /api/devices/ROOM/rollups | Last 24 coverage records and last 20 credential/health audit entries. |
| POST /api/devices/heartbeat | Device key and room_id, no energy data added. |

Health means recent validated API contact, not measured voltage, current or appliance status. Device heartbeat, valid event batches and exact retries update last_seen using server time; CSV import updates last_import_at only. Old devices may initially show no contact until the next valid request. Stale status is calculated from the configured timeout. The dataset page is manually refreshed to avoid disrupting CSV selection.

## Protocols and units

Energy is kWh (not power in kW, watts, or raw ADC values). Send timezone-offset ISO 8601 timestamps at whole minutes. Device/CSV operational history remains separate from simulation and UCI reference data. All new interval rollups use fixed Asia/Kolkata hourly buckets; a complete reading's timestamp represents its **hour start**. For true hourly data, the older source-hour or IST-aligned timestamp rule is preserved. No browser service worker queues credentials or private measurements.

**1. Existing hourly endpoint:** `POST /api/readings`, JSON:
```json
{"room_id":"HOURLY01","ts":"2026-11-28T08:00:00+05:30","kwh":0.42}
```
201 returns the stored reading and detection result. Duplicate/out-of-order timestamp → 409. The same endpoint remains compatible with v1.1 hardware. Use hourly batch mode for reliable retries with event IDs.

**2. Interval endpoint:** `POST /api/readings/interval`
```json
{"room_id":"METER01","event_id":"meter1-20261128-0800","start_ts":"2026-11-28T08:00:00+05:30","end_ts":"2026-11-28T08:15:00+05:30","kwh":0.25}
```
Interval must already have ended, be at least one minute and not cross an IST hour boundary (an end exactly at the next hour is allowed). Send non-overlapping measured segments. Out-of-order segments are accepted if non-overlapping and hour is not finalized. Zero-energy segments are valid. For example four measured 15-minute segments provide 60 minutes coverage; the hour finalizes once, producing an ordinary hourly reading and classification if a model exists. Until coverage is complete, partial energy is displayed only in meter fleet/rollup history, not hourly totals, forecasts or anomaly predictions. Do not fill missing minutes with zeros or estimate missing energy.

**3. Cumulative endpoint:** `POST /api/readings/cumulative`
```json
{"room_id":"COUNTER01","event_id":"counter-001","ts":"2026-11-28T08:00:00+05:30","total_kwh":125.5}
```
Initial sample is baseline, not consumption. Subsequent chronological same-hour samples produce energy difference. Sample at each hour boundary to avoid ambiguous cross-boundary allocation. An explicit `"reset":true` establishes a new baseline for counter reset/rollover; no energy is allocated across reset. Unexpected decrease → 409; out-of-order samples → 409. A counter segment crossing an hour boundary without a boundary reading is recorded as a gap/new baseline, not guessed or prorated. Use stable event IDs and chronological offline replay.

**4. Batch/offline endpoint:** `POST /api/readings/batch`
```json
{
  "room_id":"METER01",
  "mode":"interval",
  "events":[
    {"event_id":"m1-1","start_ts":"2026-11-28T08:00:00+05:30","end_ts":"2026-11-28T08:15:00+05:30","kwh":0.25},
    {"event_id":"m1-2","start_ts":"2026-11-28T08:15:00+05:30","end_ts":"2026-11-28T08:30:00+05:30","kwh":0.25},
    {"event_id":"m1-3","start_ts":"2026-11-28T08:30:00+05:30","end_ts":"2026-11-28T08:45:00+05:30","kwh":0.25},
    {"event_id":"m1-4","start_ts":"2026-11-28T08:45:00+05:30","end_ts":"2026-11-28T09:00:00+05:30","kwh":0.25}
  ]
}
```
1–100 events for a matching registered meter mode. Each event ID is unique within a meter; 1–80 letters/digits/dot/underscore/hyphen/colon. The server sorts by observed time, serializes write transactions and stores a canonical payload digest plus receipt. Retry with exactly the same fields and IDs. Original receipts are returned with duplicate=true; they describe the initial event result, not current rollup state. A changed event payload, overlapping segment, finalized-hour write or invalid chronology rejects the whole transaction (no new events/rollups saved). For hourly and cumulative, new timestamps must advance; interval batches can backfill absent segments. Buffer records on your hardware/client until successful response; this endpoint does not itself implement firmware storage.

Example response (abridged):
```json
{"room_id":"METER01","accepted":4,"duplicates":0,"finalized_hours":1,"results":[{"event_id":"m1-4","mode":"interval","status":"complete","rollup":{"covered_minutes":60,"energy_kwh":1.0,"state":"complete"},"duplicate":false}]}
```
Single interval and cumulative endpoints also return this envelope. 201 if any event is newly accepted, 200 if all exact duplicates; 400 invalid payload, 401 invalid/revoked key, 404 unknown room with valid legacy key (otherwise 401), 409 conflict, 413 oversized request, 503 database unavailable. On 409 inspect the error and correct source data; never blindly mint a new event ID for an old interval. Network timeout/503 can be retried with unchanged IDs. Late hourly finalization uses preceding observed readings at scoring time, without reclassifying older existing history.

## Higher-capacity CSV import

Use an **hourly** location. CSV headers `ts,kwh`, UTF-8, 20,000 rows maximum and 8 MiB maximum file size. Preview validates all records, sorts timestamps, shows date range, summed kWh, non-hourly gaps and first 10 rows without write. Confirm uses a signed file+room preview token (15 min), checks data again and verifies records follow latest reading. Changed file/destination or another writer advancing the meter requires a fresh preview. PostgreSQL COPY and vectorized scoring persist the entire validated import in one transaction. Legacy authenticated callers can still POST multipart /api/import directly; UI uses POST /api/import/preview and then /api/import with room_id, file, preview_token. Import doesn't manufacture missing hours. At least 168 completed hourly readings required for model training. Do not import UCI French local-clock data as physical campus data without explicit conversion/context.

## Cloud-only end-to-end replay (no local installation)

1. On the live site register a **dedicated demo** location REPLAY01 in interval mode; copy the scoped key. Don't replay synthetic samples into actual hardware locations.
2. GitHub repository Settings → Secrets and variables → Actions: create repository **variable** EG_REPLAY_URL containing the HTTPS Render origin, and **secret** EG_REPLAY_KEY containing the new scoped meter key. Never commit either secret or put it in source. This workflow is optional; no extra Render configuration is required.
3. Actions → EnergyGuard meter replay → Run workflow. room=REPLAY01, mode=interval, start=2026-11-28T08:00:00+05:30 or another historical unused IST hour, hours=2, send=false first. Review dry-run output. With send=true, it sends 8 fifteen-minute events. Expect 8 accepted, 2 finalized rollup hours, and 2 completed hourly records.
4. Repeat the same workflow with exactly the same room/mode/start/hours. Expect 0 accepted, 8 duplicates, 0 newly finalized hours. Refresh Dataset & devices, inspect coverage, then choose Device / CSV in the top source selector and REPLAY01.
5. For cumulative use a different registered location with cumulative mode and its own key. A baseline plus measurements at 15-minute increments yields two complete hours. Do not reuse the same location for different modes. For a real device, have the firmware/client emit the matching JSON contract over HTTPS and retain stable event IDs for resends. This replay demonstrates the transport/aggregation, not actual sensor measurements. No physical hardware or production deployment was tested by the builder.

Hardware work on electrical mains requires qualified supervision. This project only accepts already-measured values via API and does not provide mains wiring instructions.
