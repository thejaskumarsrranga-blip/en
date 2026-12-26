"""Meter event persistence and atomic rollups. Call under settings -> device row lock."""
from datetime import datetime,timedelta,timezone
from psycopg.types.json import Jsonb
from db import insert,load_model
from metering import MeterError, matches_key, counter_segment, hour_start, coverage_state, issue_key

def jsonable(v):
    if isinstance(v,datetime):return v.isoformat()
    if isinstance(v,dict):return {k:jsonable(x) for k,x in v.items()}
    if isinstance(v,(tuple,list)):return [jsonable(x) for x in v]
    return v

def get_config(c,room,lock=False):
    return c.execute('SELECT * FROM eg_device_config WHERE room_id=%s'+(' FOR UPDATE' if lock else ''),(room,)).fetchone()

def authenticate(c,room,provided,legacy,lock=True):
    cfg=get_config(c,room,lock)
    if not cfg:
        import hmac
        if legacy and provided and hmac.compare_digest(provided.encode(),legacy.encode()):raise MeterError('Register a device location first.',404)
        raise MeterError('Invalid device credentials.',401)
    if not matches_key(cfg,provided,legacy):raise MeterError('Invalid, revoked or unconfigured device key.',401)
    return cfg

def require_mode(cfg,mode):
    if cfg['mode']!=mode:raise MeterError(f"Device mode is {cfg['mode']}; use its matching API. Register a new ID to change metering protocol.",409)

def touch(c,room):
    c.execute('UPDATE eg_device_config SET last_seen=now() WHERE room_id=%s',(room,))

def audit(c,room,action):
    c.execute('INSERT INTO eg_device_audit(room_id,action) VALUES(%s,%s)',(room,action))

def rotate_key(c,room,cfg):
    token,digest=issue_key()
    c.execute("UPDATE eg_device_config SET key_hash=%s,key_state='active',key_changed_at=now() WHERE room_id=%s",(digest,room))
    audit(c,room,'key_issued' if cfg['key_state']=='legacy' else 'key_rotated')
    return token

def previous_usage(c,room,ts):
    rows=c.execute('SELECT kwh FROM eg_readings WHERE room_id=%s AND ts<%s ORDER BY ts DESC LIMIT 5',(room,ts)).fetchall()
    return [r['kwh'] for r in reversed(rows)]

def save_event(c,room,event,segment=None):
    start,end,kwh=segment if segment else (None,None,None)
    c.execute('''INSERT INTO eg_meter_events(room_id,event_id,mode,payload_hash,observed_at,start_ts,end_ts,interval_kwh,counter_kwh,reset)
                 VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)''',
              (room,event.event_id,event.mode,event.digest(),event.observed_at,start,end,kwh,event.counter,event.reset))

def validate_segment(c,room,start,end):
    bucket=hour_start(start)
    if c.execute('SELECT 1 FROM eg_readings WHERE room_id=%s AND ts=%s',(room,bucket)).fetchone():
        raise MeterError('This hour is already finalized. Do not send overlapping or additional interval data.',409)
    if c.execute('''SELECT 1 FROM eg_meter_events WHERE room_id=%s AND start_ts IS NOT NULL
                    AND start_ts<%s AND end_ts>%s LIMIT 1''',(room,end,start)).fetchone():
        raise MeterError('Interval overlaps an existing event. Resend with the original event_id for a safe retry.',409)
    return bucket

def rollup(c,room,bucket,bundle,guard):
    end=bucket+timedelta(hours=1)
    r=c.execute('''SELECT COALESCE(sum(extract(epoch FROM (end_ts-start_ts))),0)::int AS seconds,
                          COALESCE(sum(interval_kwh),0)::float AS energy
                   FROM eg_meter_events WHERE room_id=%s AND start_ts >= %s AND end_ts <= %s''',
                (room,bucket,end)).fetchone()
    seconds=r['seconds'];energy=round(r['energy'],8);state=coverage_state(seconds)
    reading=None
    if state=='complete':
        reading=insert(c,room,bucket,energy,'device',None,bundle,previous_usage(c,room,bucket),guard)
    c.execute('''INSERT INTO eg_hour_rollups(room_id,hour_ts,covered_seconds,energy_kwh,reading_id)
                 VALUES(%s,%s,%s,%s,%s)
                 ON CONFLICT(room_id,hour_ts) DO UPDATE SET covered_seconds=excluded.covered_seconds,
                 energy_kwh=excluded.energy_kwh,reading_id=excluded.reading_id,updated_at=now()''',
              (room,bucket,seconds,energy,reading['id'] if reading else None))
    return {'hour_ts':bucket,'covered_minutes':seconds//60,'energy_kwh':energy,'state':state,'reading':reading}

def process(c,room,event,bundle,guard):
    old=c.execute('SELECT payload_hash,receipt FROM eg_meter_events WHERE room_id=%s AND event_id=%s',(room,event.event_id)).fetchone()
    if old:
        if old['payload_hash']!=event.digest():raise MeterError(f'Event {event.event_id} was already used with different data.',409)
        return {**old['receipt'],'duplicate':True}
    if event.mode=='hourly':
        before=c.execute('SELECT max(ts) ts FROM eg_readings WHERE room_id=%s',(room,)).fetchone()['ts']
        if before is not None and event.observed_at<=before:raise MeterError('Duplicate or out-of-order hourly timestamp. Use the same event_id for retries or supply newer readings.',409)
        save_event(c,room,event)
        reading=insert(c,room,event.observed_at,event.energy,'device',None,bundle,previous_usage(c,room,event.observed_at),guard)
        receipt={'event_id':event.event_id,'mode':event.mode,'status':'stored','reading':reading}
    else:
        if event.mode=='interval':
            status='segment';segment=(event.start,event.end,event.energy)
        else:
            prev=c.execute("SELECT observed_at,counter_kwh FROM eg_meter_events WHERE room_id=%s AND mode='cumulative' ORDER BY observed_at DESC LIMIT 1",(room,)).fetchone()
            status,segment=counter_segment(prev['observed_at'] if prev else None,prev['counter_kwh'] if prev else None,event)
        receipt={'event_id':event.event_id,'mode':event.mode,'status':status,'observed_at':event.observed_at}
        if segment:
            bucket=validate_segment(c,room,segment[0],segment[1])
            save_event(c,room,event,segment)
            receipt['rollup']=rollup(c,room,bucket,bundle,guard)
            receipt['status']=receipt['rollup']['state']
        else:
            save_event(c,room,event)
            receipt['note']={'baseline':'Initial counter baseline; no interval energy created.','reset':'Explicit reset; new baseline established, no bridging energy created.','gap':'Counter samples straddled an IST hour boundary; new baseline established, no energy allocated to missing hours.'}[status]
    receipt=jsonable(receipt)
    c.execute('UPDATE eg_meter_events SET receipt=%s WHERE room_id=%s AND event_id=%s',(Jsonb(receipt),room,event.event_id))
    return {**receipt,'duplicate':False}

def run_batch(c,room,events,guard):
    bundle=load_model(c,room)
    results=[]
    for e in events:
        try:results.append(process(c,room,e,bundle,guard))
        except MeterError as err:raise MeterError(f'Event {e.event_id}: {err}',err.status) from err
    touch(c,room)
    accepted=sum(not r['duplicate'] for r in results)
    completed=sum(not r['duplicate'] and (r.get('rollup') or {}).get('state')=='complete' for r in results)
    return {'room_id':room,'accepted':accepted,'duplicates':len(results)-accepted,'finalized_hours':completed,'results':results}

def device_status(c):
    rows=c.execute('''SELECT m.id,m.name,m.building,m.floor,d.mode,d.key_state,d.key_changed_at,d.stale_after_minutes,
                      d.last_seen,d.last_import_at,d.created_at,
                      (SELECT max(ts) FROM eg_readings WHERE room_id=m.id) AS latest_hourly,
                      (SELECT max(observed_at) FROM eg_meter_events WHERE room_id=m.id) AS last_event,
                      (SELECT count(*) FROM eg_hour_rollups WHERE room_id=m.id AND covered_seconds<3600) AS partial_hours,
                      h.hour_ts AS rollup_hour,h.covered_seconds AS covered_seconds,h.energy_kwh AS rollup_kwh,h.reading_id AS rollup_reading_id
                      FROM eg_device_config d JOIN eg_rooms m ON m.id=d.room_id
                      LEFT JOIN LATERAL (SELECT * FROM eg_hour_rollups WHERE room_id=m.id ORDER BY hour_ts DESC LIMIT 1) h ON true
                      ORDER BY m.id''').fetchall()
    now=datetime.now(timezone.utc)
    for r in rows:
        seen=r['last_seen']
        r['health']='revoked' if r['key_state']=='revoked' else 'never_contacted' if seen is None else 'stale' if now-seen>timedelta(minutes=r['stale_after_minutes']) else 'recent_contact'
    return rows

def rollup_history(c,room,limit=24):
    return c.execute('''SELECT hour_ts,covered_seconds,energy_kwh,reading_id,updated_at
                        FROM eg_hour_rollups WHERE room_id=%s ORDER BY hour_ts DESC LIMIT %s''',(room,limit)).fetchall()

def audit_history(c,room,limit=20):
    return c.execute('SELECT action,occurred_at FROM eg_device_audit WHERE room_id=%s ORDER BY id DESC LIMIT %s',(room,limit)).fetchall()
