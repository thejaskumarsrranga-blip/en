"""Release 1 regression tests. Public UCI/PWA/auth tests need no database."""
import csv,io,json,os
from datetime import datetime,timedelta
from pathlib import Path

import pytest
from reference import reference_data,summary
from scripts.prepare_uci_sample import benchmark,complete_hours

ROOT=Path(__file__).resolve().parents[1]

def test_bundled_uci_data_and_metrics():
    meta,rows=reference_data()
    assert meta['doi']=='10.24432/C58K54'
    assert len(rows)==1311
    dates=[datetime.fromisoformat(r['source_local_hour']) for r in rows]
    assert all(b-a==timedelta(hours=1) for a,b in zip(dates,dates[1:]))
    assert all(r['kwh']>=0 for r in rows)
    expected=benchmark([(t,r['kwh']) for t,r in zip(dates,rows)])
    assert expected['methods']==meta['metrics']['methods']
    assert expected['samples']==394
    assert expected['positives']==11
    assert len(summary()['preview'])==10

def test_hour_aggregation_and_missing_minutes():
    txt='Date;Time;Global_active_power\n'+''.join(f'1/1/2008;00:{m:02}:00;2.0\n' for m in range(60))
    txt+=''.join(f'1/1/2008;01:{m:02}:00;3.0\n' for m in range(59))
    assert list(complete_hours(io.StringIO(txt)))==[(datetime(2008,1,1,0),2.0)]

@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('ADMIN_PASSWORD','test-password')
    monkeypatch.setenv('DEVICE_API_KEY','test-device-key')
    from app import app
    app.config.update(TESTING=True,SESSION_COOKIE_SECURE=False)
    with app.test_client() as c:yield c

def sign_in(c):
    assert c.get('/login').status_code==200
    with c.session_transaction() as s: token=s['login_csrf']
    assert c.post('/login',data={'password':'test-password','csrf':token}).status_code==302

def test_pwa_manifest_and_public_assets(client):
    c=client
    r=c.get('/manifest.webmanifest')
    assert r.status_code==200 and r.mimetype=='application/manifest+json'
    manifest=json.loads(r.data)
    assert manifest['display']=='standalone' and manifest['scope']=='/'
    assert {i['sizes'] for i in manifest['icons']}=={'192x192','512x512'}
    for icon in manifest['icons']:
        res=c.get(icon['src']);assert res.status_code==200 and res.mimetype=='image/png'
    sw=c.get('/sw.js');assert sw.status_code==200 and sw.headers['Service-Worker-Allowed']=='/'
    assert 'no-store' in sw.headers['Cache-Control']
    assert c.get('/static/offline.html').status_code==200
    html=c.get('/login').get_data(as_text=True);assert 'manifest.webmanifest' in html and 'install-app' in html

def test_reference_auth_and_csv(client):
    c=client
    assert c.get('/api/reference/uci').status_code==401
    assert c.get('/api/reference/uci.csv').status_code==401
    sign_in(c)
    assert 'manifest.webmanifest' in c.get('/').get_data(as_text=True)
    meta=c.get('/api/reference/uci');assert meta.status_code==200
    assert meta.json['hours']==1311 and 'no-store' in meta.headers['Cache-Control']
    result=c.get('/api/reference/uci.csv');assert result.status_code==200
    assert 'attachment' in result.headers['Content-Disposition']
    assert len(list(csv.DictReader(io.StringIO(result.get_data(as_text=True)))))==1311
    assert c.post('/api/logout').status_code==403

def test_ingestion_error_contract_without_database(client):
    c=client
    assert c.post('/api/readings',json={}).status_code==401
    k={'X-Device-Key':'test-device-key'}
    assert c.post('/api/readings',headers=k,json={'kwh':-1}).status_code==400
    assert c.post('/api/readings',headers=k,json={'kwh':1,'ts':'not-a-date'}).status_code==400
