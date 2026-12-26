"""Full Postgres integration tests; only run against a disposable TEST database."""
import os,io
from datetime import datetime,timedelta
import pytest
pytestmark=pytest.mark.skipif(os.getenv('RUN_DB_TESTS')!='1',reason='Requires disposable PostgreSQL database and dependencies')

@pytest.fixture(scope='module')
def client():
    os.environ.update(ADMIN_PASSWORD='test-only-password',SECRET_KEY='test-only-secret',DEVICE_API_KEY='test-device-key',COOKIE_SECURE='0')
    from app import app
    from db import initialize
    initialize();app.config['TESTING']=True
    with app.test_client() as c:
        c.get('/login')
        with c.session_transaction() as s: token=s['login_csrf']
        assert c.post('/login',data={'password':'test-only-password','csrf':token}).status_code==302
        with c.session_transaction() as s: csrf=s['csrf']
        yield c,{'X-CSRF-Token':csrf}

def test_initial_database(client):
    from db import connect,initialize
    c,h=client
    assert c.get('/health').status_code==200
    assert c.get('/').status_code==200
    assert c.get('/api/state').status_code==200
    with connect() as d: assert d.execute('SELECT count(*) n FROM eg_readings').fetchone()['n']==8640
    assert initialize() is False
    with connect() as d: assert d.execute('SELECT count(*) n FROM eg_readings').fetchone()['n']==8640
    assert c.post('/api/simulate/next',json={}).status_code==403

def test_simulation_and_alert_review(client):
    c,h=client;before=c.get('/api/state').json
    r=c.post('/api/simulate/next',headers=h,json={'room':'204','multiplier':12});assert r.status_code==200,r.json
    assert len(r.json['readings'])==6
    target=next(x for x in r.json['readings'] if x['room_id']=='204'); assert target['score'] is not None; assert target['flagged']==(target['score']>0 and target['ratio']>=1.8)
    after=c.get('/api/state').json;assert after['clock']!=before['clock'];a=next(x for x in after['alerts'] if x['room_id']=='204')
    assert c.patch('/api/anomalies/'+str(a['id']),headers=h,json={'status':'reviewed','note':'CI test'}).status_code==200
    assert c.get('/api/export/alerts').status_code==200
    assert c.get('/api/export/readings').status_code==200

def test_settings(client):
    c,h=client;s=c.get('/api/state').json['settings'];s['tariff']=8.5
    assert c.put('/api/settings',headers=h,json=s).status_code==200
    assert c.get('/api/state').json['settings']['tariff']==8.5
    s['guard']=-1;assert c.put('/api/settings',headers=h,json=s).status_code==400

def test_device_ingestion_import(client):
    c,h=client;assert c.post('/api/devices',headers=h,json={'id':'TEST01','name':'Test location','building':'Lab','floor':1}).status_code==200
    from ml import IST
    t=datetime.now(IST).replace(minute=0,second=0,microsecond=0)-timedelta(days=8)
    d={'room_id':'TEST01','ts':t.isoformat(),'kwh':.4}
    assert c.post('/api/readings',json=d).status_code==401
    key={'X-Device-Key':'test-device-key'}
    assert c.post('/api/readings',json=d,headers=key).status_code==201
    assert c.post('/api/readings',json=d,headers=key).status_code==409
    content='ts,kwh\n'+''.join(f'{(t+timedelta(hours=i)).isoformat()},{.4+(i%24)/24:.3f}\n' for i in range(1,169))
    r=c.post('/api/import',headers=h,data={'room_id':'TEST01','file':(io.BytesIO(content.encode()),'test.csv')});assert r.status_code==200,r.json
    assert c.post('/api/retrain',headers=h,json={'room':'TEST01'}).json['trained']==['TEST01']
    # Trained CSV import uses bulk scoring/alert creation; verify score contract and data persisted.
    later=t+timedelta(hours=169)
    payload=f'ts,kwh\n{later.isoformat()},12.0\n'.encode()
    r=c.post('/api/import',headers=h,data={'room_id':'TEST01','file':(io.BytesIO(payload),'spike.csv')});assert r.status_code==200,r.json
    from db import connect
    with connect() as db:
        stored=db.execute('SELECT id,expected,score,flagged FROM eg_readings WHERE room_id=%s AND ts=%s',('TEST01',later)).fetchone()
        assert stored['expected'] is not None and stored['score'] is not None
        if stored['flagged']:
            assert db.execute('SELECT id FROM eg_alerts WHERE reading_id=%s',(stored['id'],)).fetchone()

    assert c.get('/api/state?scope=device&room=TEST01').json['selected']=='TEST01'

def test_release1_consistent_snapshot_and_filter(client):
    import csv,io
    c,h=client
    for scope,room in [('simulation','204'),('device','TEST01')]:
        s=c.get(f'/api/state?scope={scope}&room={room}').json
        assert s['version']=='1.2.0' and s['uci']['hours']==1311
        assert s['snapshot_at']
        loc=next(r for r in s['rooms'] if r['id']==s['selected'])
        if loc['reading_id'] is not None:
            last=s['series'][-1]
            assert loc['reading_id']==last['id']
            assert loc['kwh']==last['kwh'] and loc['expected']==last['expected'] and loc['flagged']==last['flagged']
        assert all(a['source']==scope for a in s['alerts'])
    export=c.get('/api/export/alerts?scope=simulation&filter=high')
    assert export.status_code==200
    rows=list(csv.DictReader(io.StringIO(export.get_data(as_text=True))))
    assert all(r['severity']=='high' for r in rows)
    assert c.get('/api/export/alerts?scope=simulation&filter=invalid').status_code==400
