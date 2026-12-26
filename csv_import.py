"""Preflight and vectorized import for hourly CSV history."""
from datetime import datetime,timedelta,timezone
import csv,io,hashlib
import numpy as np
from metering import MeterError, parse_timestamp, finite_number, MAX_KWH
from ml import features

MAX_ROWS=20000
MAX_BYTES=8*1024*1024

def parse_csv(raw,now=None):
    if not raw or len(raw)>MAX_BYTES:raise MeterError('CSV must contain data and be no larger than 8 MiB.',413 if len(raw)>MAX_BYTES else 400)
    try:reader=csv.DictReader(io.StringIO(raw.decode('utf-8-sig'),newline=''))
    except UnicodeError:raise MeterError('CSV must be UTF-8.')
    try:headers=reader.fieldnames
    except csv.Error as err:raise MeterError(f'CSV header parse error: {err}') from err
    if not headers or not {'ts','kwh'}.issubset(headers) or len(set(headers))!=len(headers):raise MeterError('CSV must have unique headers including ts,kwh.')
    rows=[];seen=set();now=now or datetime.now(timezone.utc)
    try:
        for i,r in enumerate(reader):
            if i>=MAX_ROWS:raise MeterError(f'Maximum {MAX_ROWS:,} rows per import.')
            if None in r:raise MeterError(f'CSV row {reader.line_num}: too many columns.')
            try:
                ts=parse_timestamp(r.get('ts'),hourly=True,now=now);kwh=finite_number(r.get('kwh'),0,MAX_KWH,'kwh')
                if ts in seen:raise MeterError('Duplicate timestamp.')
            except MeterError as err:raise MeterError(f'CSV row {reader.line_num}: {err}',err.status) from err
            seen.add(ts);rows.append((ts,kwh))
    except csv.Error as err:raise MeterError(f'CSV parse error: {err}') from err
    if not rows:raise MeterError('CSV has no data.')
    rows.sort()
    return rows,hashlib.sha256(raw).hexdigest()

def preview(rows):
    gaps=sum(b[0]-a[0]!=timedelta(hours=1) for a,b in zip(rows,rows[1:]))
    return {'rows':len(rows),'start':rows[0][0],'end':rows[-1][0],'energy_kwh':round(sum(k for _,k in rows),4),
            'non_hourly_gaps':gaps,'sample':[{'ts':t,'kwh':k} for t,k in rows[:10]],
            'note':'CSV is sorted chronologically. Gaps are not filled; rolling features use observed readings. No records written during preview.'}

def score_rows(rows,bundle,prior,guard):
    if not bundle:return [(ts,k,None,None,None,False) for ts,k in rows]
    history=list(prior)[-5:];X=[];expected=[]
    for ts,k in rows:
        x,e=features(ts,k,history,bundle['profile'],bundle['fallback'])
        X.append(x);expected.append(e);history=(history+[k])[-5:]
    scores=-bundle['model'].decision_function(np.asarray(X,dtype=float))
    return [(ts,k,round(e,4),round(k/e,4),round(float(score),6),bool(score>0 and k/e>=guard)) for (ts,k),e,score in zip(rows,expected,scores)]

def bulk_store(c,room,rows,bundle,prior,guard):
    vals=score_rows(rows,bundle,prior,guard)
    with c.cursor() as cur:
        with cur.copy('COPY eg_readings(room_id,ts,kwh,expected,ratio,score,flagged,source,gt) FROM STDIN') as cp:
            for ts,k,e,ratio,score,flag in vals:cp.write_row((room,ts,k,e,ratio,score,flag,'device',None))
    c.execute("""INSERT INTO eg_alerts(reading_id,severity,message)
                 SELECT id, CASE WHEN ratio>=5 THEN 'high' WHEN ratio>=3 THEN 'medium' ELSE 'low' END,
                 format('%%s kWh vs %%s expected (%%s×); investigation recommended.',round(kwh::numeric,2),round(expected::numeric,2),round(ratio::numeric,1))
                 FROM eg_readings WHERE room_id=%s AND ts >= %s AND ts <= %s AND flagged
                 ON CONFLICT(reading_id) DO NOTHING""",(room,rows[0][0],rows[-1][0]))
    return sum(v[-1] for v in vals)
