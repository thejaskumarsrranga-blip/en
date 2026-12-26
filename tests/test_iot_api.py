"""PostgreSQL integration: migration, atomicity, device authentication and imports."""
import io,os
from datetime import datetime,timedelta
import pytest
pytestmark=pytest.mark.skipif(os.getenv('RUN_DB_TESTS')!='1',reason='Requires disposable PostgreSQL database')
from ml import IST
T=datetime(2025,1,1,8,tzinfo=IST)

@pytest.fixture(scope='module')
def client():
    os.environ.update(ADMIN_PASSWORD='test-only-password',SECRET_KEY='test-only-secret',DEVICE_API_KEY='test-device-key',COOKIE_SECURE='0')
    from app import app
    from db import initialize
    initialize();app.config.update(TESTING=True,SESSION_COOKIE_SECURE=False)
    with app.test_client() as c:
        with c.session_transaction() as s:s['admin']=True;s['csrf']='iot-csrf'
        yield c,{'X-CSRF-Token':'iot-csrf'}

def create(client,rid,mode):
    c,h=client;r=c.post('/api/devices',headers=h,json={'id':rid,'name':rid,'building':'Test','mode':mode,'issue_key':True})
    assert r.status_code==200,r.json
    return {'X-Device-Key':r.json['device_key']}

def interval(i,start,end,kwh=.25):
    return {'event_id':f'e{i}','start_ts':(T+timedelta(minutes=start)).isoformat(),'end_ts':(T+timedelta(minutes=end)).isoformat(),'kwh':kwh}

def batch(c,key,room,mode,events):
    return c.post('/api/readings/batch',headers=key,json={'room_id':room,'mode':mode,'events':events})

def test_interval_rollup_and_atomicity(client):
    c,h=client;room='INT_TEST';key=create(client,room,'interval')
    a=interval(1,0,15);b=interval(2,15,30);cc=interval(3,30,45);d=interval(4,45,60)
    assert batch(c,{'X-Device-Key':'test-device-key'},room,'interval',[a]).status_code==401
    first=batch(c,key,room,'interval',[b]);assert first.status_code==201,first.json
    assert first.json['results'][0]['rollup']['covered_minutes']==15
    from db import connect
    with connect() as db: assert db.execute('SELECT count(*) n FROM eg_readings WHERE room_id=%s',(room,)).fetchone()['n']==0
    assert batch(c,key,room,'interval',[b]).status_code==200
    assert batch(c,key,room,'interval',[dict(b,kwh=.5)]).status_code==409
    assert batch(c,key,room,'interval',[a,interval(90,20,30)]).status_code==409
    with connect() as db:assert db.execute('SELECT count(*) n FROM eg_meter_events WHERE room_id=%s',(room,)).fetchone()['n']==1
    r=batch(c,key,room,'interval',[d,cc,a]);assert r.status_code==201,r.json
    assert r.json['finalized_hours']==1
    assert batch(c,key,room,'interval',[a,b,cc,d]).json['duplicates']==4
    assert batch(c,key,room,'interval',[interval(100,0,60)]).status_code==409
    with connect() as db:
        rows=db.execute('SELECT ts,kwh FROM eg_readings WHERE room_id=%s',(room,)).fetchall()
        assert len(rows)==1 and rows[0]['ts']==T and rows[0]['kwh']==1
    status=next(x for x in c.get('/api/devices/health').json['devices'] if x['id']==room)
    assert status['health']=='recent_contact' and status['partial_hours']==0 and 'key_hash' not in status
    assert c.get('/api/devices/'+room+'/rollups').json['hours'][0]['covered_seconds']==3600
    single={'room_id':room,**interval(101,60,75)}
    assert c.post('/api/readings/interval',headers=key,json=single).status_code==201
    assert c.post('/api/readings/interval',headers=key,json=single).status_code==200

def test_counter_and_key_management(client):
    c,h=client;room='CUM_TEST';key=create(client,room,'cumulative')
    def ct(i,minutes,k,reset=False):return {'event_id':f'c{i}','ts':(T+timedelta(minutes=minutes)).isoformat(),'total_kwh':k,'reset':reset}
    events=[ct(i,i*15,100+i*.25) for i in range(5)]
    r=batch(c,key,room,'cumulative',events);assert r.status_code==201,r.json
    assert r.json['results'][0]['status']=='baseline' and r.json['finalized_hours']==1
    assert batch(c,key,room,'cumulative',[ct(9,75,1)]).status_code==409
    assert batch(c,key,room,'cumulative',[ct(9,75,1,True)]).json['results'][0]['status']=='reset'
    assert batch(c,key,room,'cumulative',[ct(10,135,2)]).json['results'][0]['status']=='gap'
    single={'room_id':room,**ct(11,150,2.3)}
    assert c.post('/api/readings/cumulative',headers=key,json=single).status_code==201
    assert c.post('/api/readings/cumulative',headers=key,json=single).status_code==200
    assert c.post('/api/devices/heartbeat',headers=key,json={'room_id':room}).status_code==200
    new=c.post('/api/devices/'+room+'/key',headers=h,json={});assert new.status_code==200
    key2={'X-Device-Key':new.json['device_key']}
    assert c.post('/api/devices/heartbeat',headers=key,json={'room_id':room}).status_code==401
    assert c.put('/api/devices/'+room+'/health',headers=h,json={'stale_after_minutes':15}).status_code==200
    assert c.delete('/api/devices/'+room+'/key',headers=h).status_code==200
    assert c.post('/api/devices/heartbeat',headers=key2,json={'room_id':room}).status_code==401
    audit=c.get('/api/devices/'+room+'/rollups').json['audit'];assert {'key_rotated','key_revoked','health_configured'}<={a['action'] for a in audit}

def test_large_csv_preview_and_migration(client):
    c,h=client;room='CSV_TEST';create(client,room,'hourly')
    raw=('ts,kwh\n'+''.join(f'{(T+timedelta(hours=i)).isoformat()},0.3\n' for i in range(2500))).encode()
    def body(data,token=None):
        d={'room_id':room,'file':(io.BytesIO(data),'data.csv')}
        if token is not None:d['preview_token']=token
        return d
    r=c.post('/api/import/preview',headers=h,data=body(raw));assert r.status_code==200,r.json
    assert r.json['rows']==2500;token=r.json['preview_token']
    from db import connect,initialize
    with connect() as db:assert db.execute('SELECT count(*) n FROM eg_readings WHERE room_id=%s',(room,)).fetchone()['n']==0
    assert c.post('/api/import',headers=h,data=body(raw.replace(b'0.3',b'0.4'),token)).status_code==409
    r=c.post('/api/import',headers=h,data=body(raw,token));assert r.status_code==200,r.json
    assert r.json['imported']==2500
    assert c.post('/api/import',headers=h,data=body(raw,token)).status_code==409
    status=next(x for x in c.get('/api/devices/health').json['devices'] if x['id']==room)
    assert status['health']=='never_contacted' and status['last_import_at']
    with connect() as db:before=db.execute('SELECT count(*) n FROM eg_readings').fetchone()['n']
    assert initialize() is False
    with connect() as db:
        assert db.execute('SELECT count(*) n FROM eg_readings').fetchone()['n']==before
        assert db.execute('SELECT version FROM eg_schema_versions WHERE version=2').fetchone()['version']==2

def test_legacy_configuration_backfill(client):
    """A room created by v1.1 before schema v2 retains hourly shared-key access."""
    c,h=client;room='LEGACY_MIG'
    from db import connect,initialize
    with connect() as db:
        db.execute("INSERT INTO eg_rooms(id,name,building,floor,kind,scale,source) VALUES(%s,'Legacy','Lab',1,'device',1,'device')",(room,))
        db.execute("INSERT INTO eg_readings(room_id,ts,kwh,source) VALUES(%s,%s,0.42,'device')",(room,T))
    assert initialize() is False
    status=next(x for x in c.get('/api/devices/health').json['devices'] if x['id']==room)
    assert status['mode']=='hourly' and status['key_state']=='legacy'
    data={'room_id':room,'ts':(T+timedelta(hours=1)).isoformat(),'kwh':0.58}
    assert c.post('/api/readings',headers={'X-Device-Key':'test-device-key'},json=data).status_code==201
    with connect() as db:
        assert db.execute('SELECT sum(kwh) n FROM eg_readings WHERE room_id=%s',(room,)).fetchone()['n']==1.0

def test_hourly_batch_idempotence(client):
    c,h=client;room='HOUR_BATCH';key=create(client,room,'hourly')
    events=[{'event_id':f'h{i}','ts':(T+timedelta(hours=i)).isoformat(),'kwh':.5} for i in range(2)]
    r=batch(c,key,room,'hourly',events[::-1]);assert r.status_code==201,r.json
    assert r.json['accepted']==2
    assert batch(c,key,room,'hourly',events).json['duplicates']==2
    assert batch(c,key,room,'hourly',[dict(events[0],event_id='new-id')]).status_code==409
