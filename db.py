import os,pickle,json
from datetime import datetime,timedelta,timezone
import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from ml import ROOMS,dataset,fit,classify,evaluate

SCHEMA='''
CREATE TABLE IF NOT EXISTS eg_rooms (id TEXT PRIMARY KEY, name TEXT NOT NULL, building TEXT NOT NULL, floor INTEGER NOT NULL, kind TEXT NOT NULL, scale DOUBLE PRECISION NOT NULL, source TEXT NOT NULL DEFAULT 'simulation');
CREATE TABLE IF NOT EXISTS eg_readings (id BIGSERIAL PRIMARY KEY, room_id TEXT NOT NULL REFERENCES eg_rooms(id), ts TIMESTAMPTZ NOT NULL, kwh DOUBLE PRECISION NOT NULL CHECK(kwh>=0), expected DOUBLE PRECISION, ratio DOUBLE PRECISION, score DOUBLE PRECISION, flagged BOOLEAN NOT NULL DEFAULT FALSE, source TEXT NOT NULL, gt BOOLEAN, UNIQUE(room_id,ts));
CREATE INDEX IF NOT EXISTS eg_readings_ts ON eg_readings(ts DESC);
CREATE TABLE IF NOT EXISTS eg_alerts (id BIGSERIAL PRIMARY KEY, reading_id BIGINT UNIQUE NOT NULL REFERENCES eg_readings(id), severity TEXT NOT NULL, message TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'new', note TEXT NOT NULL DEFAULT '', reviewed_at TIMESTAMPTZ);
CREATE TABLE IF NOT EXISTS eg_settings (id INTEGER PRIMARY KEY CHECK(id=1), tariff DOUBLE PRECISION NOT NULL, carbon DOUBLE PRECISION NOT NULL, guard DOUBLE PRECISION NOT NULL, contamination DOUBLE PRECISION NOT NULL, clock TIMESTAMPTZ NOT NULL, budget DOUBLE PRECISION NOT NULL);
CREATE TABLE IF NOT EXISTS eg_models (room_id TEXT PRIMARY KEY REFERENCES eg_rooms(id), payload BYTEA NOT NULL, trained_at TIMESTAMPTZ NOT NULL DEFAULT now(), samples INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS eg_evaluation (id INTEGER PRIMARY KEY CHECK(id=1), payload JSONB NOT NULL);
'''

def connect():
    url=os.environ.get('DATABASE_URL','')
    if not url: raise RuntimeError('DATABASE_URL is required; configure your Neon connection string.')
    from psycopg.conninfo import conninfo_to_dict
    opts=conninfo_to_dict(url)
    ssl=os.environ.get('DB_SSLMODE',opts.get('sslmode','require'))
    return psycopg.connect(url,row_factory=dict_row,connect_timeout=15,sslmode=ssl,prepare_threshold=None)

def store_model(c,room,b):
    c.execute('INSERT INTO eg_models(room_id,payload,samples) VALUES(%s,%s,%s) ON CONFLICT(room_id) DO UPDATE SET payload=excluded.payload,samples=excluded.samples,trained_at=now()', (room,pickle.dumps(b),b['count']))

def load_model(c,room):
    r=c.execute('SELECT payload FROM eg_models WHERE room_id=%s',(room,)).fetchone()
    return pickle.loads(bytes(r['payload'])) if r else None

def insert(c,room,ts,k,source,gt,b,prior,guard):
    d=classify(b,ts,k,prior,guard)
    r=c.execute('INSERT INTO eg_readings(room_id,ts,kwh,expected,ratio,score,flagged,source,gt) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id',(room,ts,k,d['expected'],d['ratio'],d['score'],d['flagged'],source,gt)).fetchone()
    if d['flagged']: c.execute('INSERT INTO eg_alerts(reading_id,severity,message) VALUES(%s,%s,%s)',(r['id'],d['severity'],d['message']))
    return dict(id=r['id'],room_id=room,ts=ts,kwh=k,**d)

def initialize():
    with connect() as c:
        c.execute('SELECT pg_advisory_xact_lock(7942026)')
        c.execute(SCHEMA)
        from migrations import migrate
        migrate(c)
        if c.execute('SELECT id FROM eg_settings WHERE id=1').fetchone(): return False
        # Align virtual clock to Indian hourly boundaries (UTC offset :30).
        from ml import IST
        anchor=(datetime.now(IST).replace(minute=0,second=0,microsecond=0)-timedelta(hours=1)).astimezone(timezone.utc)
        c.execute('INSERT INTO eg_settings VALUES(1,7,.71,1.8,.02,%s,5000)',(anchor,))
        all_rows=[]
        for i,room in enumerate(ROOMS):
            c.execute('INSERT INTO eg_rooms(id,name,building,floor,kind,scale) VALUES(%s,%s,%s,%s,%s,%s)',room)
            rows=dataset(anchor,room,42+i); all_rows.append(rows); b=fit(rows[:1008]); store_model(c,room[0],b)
            # Vectorised scoring for initial history, then bulk insert; train history is not treated as held-out performance.
            from ml import matrix
            X=matrix(rows,b['profile'],b['fallback']); scores=-b['model'].decision_function(X); vals=[]
            for j,(ts,k,gt) in enumerate(rows):
                exp=k/float(X[j,4]); ratio=float(X[j,4]); score=float(scores[j]); flagged=bool(score>0 and ratio>=1.8 and j>=1008)
                vals.append((room[0],ts,k,round(exp,4),round(ratio,4),round(score,6),flagged,'simulation',gt))
            with c.cursor() as cur:
                with cur.copy('COPY eg_readings(room_id,ts,kwh,expected,ratio,score,flagged,source,gt) FROM STDIN') as cp:
                    for val in vals: cp.write_row(val)
        c.execute("INSERT INTO eg_alerts(reading_id,severity,message) SELECT id,CASE WHEN ratio>=5 THEN 'high' WHEN ratio>=3 THEN 'medium' ELSE 'low' END,format('%s kWh vs %s expected (%s×); investigation recommended.',round(kwh::numeric,2),round(expected::numeric,2),round(ratio::numeric,1)) FROM eg_readings WHERE flagged")
        c.execute('INSERT INTO eg_evaluation VALUES(1,%s)',(Jsonb(evaluate(all_rows)),))
        return True

if __name__=='__main__':
    print('EnergyGuard initialized' if initialize() else 'Existing EnergyGuard database preserved',flush=True)
