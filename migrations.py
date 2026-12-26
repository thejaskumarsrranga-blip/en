"""Additive, transactional database upgrades. Called under startup advisory lock."""
V2_SQL = """
CREATE TABLE IF NOT EXISTS eg_schema_versions (
 version INTEGER PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS eg_device_config (
 room_id TEXT PRIMARY KEY REFERENCES eg_rooms(id),
 mode TEXT NOT NULL DEFAULT 'hourly' CHECK(mode IN ('hourly','interval','cumulative')),
 key_state TEXT NOT NULL DEFAULT 'legacy' CHECK(key_state IN ('legacy','active','revoked')),
 key_hash TEXT,
 key_changed_at TIMESTAMPTZ,
 stale_after_minutes INTEGER NOT NULL DEFAULT 90 CHECK(stale_after_minutes BETWEEN 1 AND 10080),
 last_seen TIMESTAMPTZ,
 last_import_at TIMESTAMPTZ,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 CHECK ((key_state='active' AND key_hash IS NOT NULL) OR (key_state<>'active' AND key_hash IS NULL))
);
CREATE TABLE IF NOT EXISTS eg_meter_events (
 room_id TEXT NOT NULL REFERENCES eg_device_config(room_id),
 event_id TEXT NOT NULL,
 mode TEXT NOT NULL CHECK(mode IN ('hourly','interval','cumulative')),
 payload_hash TEXT NOT NULL,
 observed_at TIMESTAMPTZ NOT NULL,
 start_ts TIMESTAMPTZ,
 end_ts TIMESTAMPTZ,
 interval_kwh DOUBLE PRECISION,
 counter_kwh DOUBLE PRECISION,
 reset BOOLEAN NOT NULL DEFAULT FALSE,
 received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 receipt JSONB NOT NULL DEFAULT '{}'::jsonb,
 PRIMARY KEY(room_id,event_id),
 CHECK ((start_ts IS NULL AND end_ts IS NULL AND interval_kwh IS NULL) OR
        (start_ts IS NOT NULL AND end_ts IS NOT NULL AND start_ts<end_ts AND interval_kwh>=0)),
 CHECK(counter_kwh IS NULL OR counter_kwh>=0)
);
CREATE INDEX IF NOT EXISTS eg_meter_event_time ON eg_meter_events(room_id, observed_at DESC);
CREATE INDEX IF NOT EXISTS eg_meter_event_segment ON eg_meter_events(room_id, start_ts, end_ts) WHERE start_ts IS NOT NULL;
CREATE TABLE IF NOT EXISTS eg_hour_rollups (
 room_id TEXT NOT NULL REFERENCES eg_device_config(room_id),
 hour_ts TIMESTAMPTZ NOT NULL,
 covered_seconds INTEGER NOT NULL CHECK(covered_seconds BETWEEN 0 AND 3600),
 energy_kwh DOUBLE PRECISION NOT NULL CHECK(energy_kwh>=0),
 reading_id BIGINT UNIQUE REFERENCES eg_readings(id),
 updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 PRIMARY KEY(room_id,hour_ts),
 CHECK ((covered_seconds=3600 AND reading_id IS NOT NULL) OR (covered_seconds<3600 AND reading_id IS NULL))
);
CREATE TABLE IF NOT EXISTS eg_device_audit (
 id BIGSERIAL PRIMARY KEY,
 room_id TEXT NOT NULL REFERENCES eg_device_config(room_id),
 action TEXT NOT NULL CHECK(action IN ('registered','key_issued','key_rotated','key_revoked','health_configured')),
 occurred_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS eg_device_audit_room ON eg_device_audit(room_id, occurred_at DESC);
"""

def migrate(c):
    c.execute(V2_SQL)
    # Existing devices keep working with hourly ingestion and the original shared key.
    # Existing readings, settings, models, alerts and evaluation are not changed.
    c.execute("""INSERT INTO eg_device_config(room_id,mode,key_state,stale_after_minutes)
                 SELECT id,'hourly','legacy',90 FROM eg_rooms WHERE source='device'
                 ON CONFLICT(room_id) DO NOTHING""")
    c.execute("INSERT INTO eg_schema_versions(version) VALUES(2) ON CONFLICT DO NOTHING")
