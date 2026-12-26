import io
from datetime import datetime,timedelta,timezone
import pytest
from metering import *
from csv_import import parse_csv,preview,score_rows,MAX_ROWS
from scripts.replay_meter import build_events
from ml import IST,fit,classify

T=datetime(2026,1,1,8,tzinfo=IST)
NOW=T+timedelta(days=2)
def interval(i,start,end,kwh=.25):
    return {'event_id':f'e{i}','start_ts':(T+timedelta(minutes=start)).isoformat(),'end_ts':(T+timedelta(minutes=end)).isoformat(),'kwh':kwh}
def counter(i,minute,kwh,reset=False):
    return normalize_event('cumulative',{'event_id':f'c{i}','ts':(T+timedelta(minutes=minute)).isoformat(),'total_kwh':kwh,'reset':reset},NOW)

def test_interval_alignment_and_digest():
    ev=normalize_event('interval',interval(1,0,15),NOW)
    assert hour_start(ev.start)==T
    assert ev.digest()==normalize_event('interval',interval(1,0,15),NOW).digest()
    assert ev.digest()!=normalize_event('interval',interval(1,0,15,.3),NOW).digest()
    for invalid in [interval(1,45,61),interval(1,15,15),interval(1,0,15,-1),interval(1,0,15,float('nan'))]:
        with pytest.raises(MeterError):normalize_event('interval',invalid,NOW)
    assert normalize_event('interval',interval(2,45,60),NOW).end==T+timedelta(hours=1)

def test_batch_order_bounds_and_timestamp():
    events=normalize_batch('interval',[interval(2,15,30),interval(1,0,15)],NOW)
    assert [e.event_id for e in events]==['e1','e2']
    for invalid in [[],[interval(1,0,15)]*101,{}]:
        with pytest.raises(MeterError):normalize_batch('interval',invalid,NOW)
    for invalid in ['2026-01-01T08:00:00','2026-01-01T08:00:01+05:30','2027-01-01T08:00:00+05:30']:
        with pytest.raises(MeterError):parse_timestamp(invalid,now=NOW)
    with pytest.raises(MeterError):normalize_event('interval',interval(1,0,15),T)

def test_counter_and_coverage():
    a=counter(0,0,10);b=counter(1,15,10.4)
    assert counter_segment(None,None,a)==('baseline',None)
    status,segment=counter_segment(a.observed_at,a.counter,b)
    assert status=='segment' and segment[2]==.4
    with pytest.raises(MeterError):counter_segment(b.observed_at,b.counter,counter(2,30,1))
    assert counter_segment(b.observed_at,b.counter,counter(2,30,1,True))==('reset',None)
    assert counter_segment(b.observed_at,b.counter,counter(3,75,11))==('gap',None)
    assert coverage_state(3599)=='partial' and coverage_state(3600)=='complete'
    with pytest.raises(MeterError):coverage_state(3601)

def test_scoped_keys():
    token,digest=issue_key()
    assert token!=digest and len(digest)==64
    assert matches_key({'key_state':'active','mode':'interval','key_hash':digest},token,'legacy')
    assert not matches_key({'key_state':'active','mode':'hourly','key_hash':digest},'legacy','legacy')
    assert matches_key({'key_state':'legacy','mode':'hourly'},'legacy','legacy')
    assert not matches_key({'key_state':'revoked','mode':'hourly'},'legacy','legacy')

def test_csv_preview_validation_and_scoring():
    rows,digest=parse_csv(b'ts,kwh\n2026-01-01T09:00:00+05:30,0.3\n2026-01-01T08:00:00+05:30,0.4\n',NOW)
    assert rows[0][0]==T and preview(rows)['energy_kwh']==.7 and len(digest)==64
    for raw in [b'bad,header\n1,2\n',b'ts,kwh\n2026-01-01T08:00:00+05:30,nan\n',b'ts,kwh\n2026-01-01T08:00:00+05:30,1\n2026-01-01T08:00:00+05:30,2\n']:
        with pytest.raises(MeterError):parse_csv(raw,NOW)
    train=[(T-timedelta(hours=168-i),.2+i%3*.1) for i in range(168)]
    bundle=fit(train);prior=[x[1] for x in train[-5:]];scored=score_rows(rows,bundle,prior,1.8)
    for (ts,k,e,ratio,score,flag) in scored:
        d=classify(bundle,ts,k,prior)
        assert (e,ratio,score,flag)==(d['expected'],d['ratio'],d['score'],d['flagged'])
        prior=(prior+[k])[-5:]
    assert len(score_rows(rows,None,[],1.8))==2

def test_limit_and_replay():
    start=T-timedelta(hours=MAX_ROWS+1)
    raw=('ts,kwh\n'+''.join(f'{(start+timedelta(hours=i)).isoformat()},.3\n' for i in range(MAX_ROWS+1))).encode()
    with pytest.raises(MeterError,match='20,000'):parse_csv(raw,NOW)
    for mode,count in [('hourly',2),('interval',8),('cumulative',9)]:
        events=build_events('REPLAY_TEST',mode,T,2)
        assert len(events)==count and events==build_events('REPLAY_TEST',mode,T,2)
        assert len(normalize_batch(mode,events,NOW))==count
