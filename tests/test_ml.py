from datetime import datetime,timezone,timedelta
import pytest
from ml import ROOMS,dataset,fit,classify,evaluate,context,matrix

ANCHOR=datetime(2026,11,30,9,30,tzinfo=timezone.utc)
@pytest.fixture(scope='module')
def series(): return [dataset(ANCHOR,r,42+i) for i,r in enumerate(ROOMS)]

def test_seed(series):
    assert sum(map(len,series))==8640
    assert all(all((b[0]-a[0])==timedelta(hours=1) for a,b in zip(s,s[1:])) for s in series)
    assert all(not gt for s in series for _,_,gt in s[:1008])
    assert any(gt for s in series for _,_,gt in s[1008:])

def test_contextual_detection(series):
    s=series[3];b=fit(s[:1008]);t=datetime(2026,11,29,21,30,tzinfo=timezone.utc) # 03:00 IST
    assert context(t)[1]==3
    expected=b['profile'][context(t)]
    assert not classify(b,t,expected,[expected]*5)['flagged']
    anomaly=classify(b,t,expected*8,[expected]*5)
    assert anomaly['flagged'] and anomaly['severity']=='high'
    assert classify(None,t,2.5,[])['expected'] is None

def test_evaluation(series):
    e=evaluate(series)
    assert e['samples']==2592
    assert len(e['methods'])==4 and len(e['sensitivity'])==4
    for m in e['methods']:
        assert m['tp']+m['fp']+m['tn']+m['fn']==e['samples']
        assert 0<=m['f1']<=1
    assert e['methods'][-1]['f1']>e['methods'][0]['f1']

def test_no_future_rolling(series):
    b=fit(series[0][:1008]);rows=series[0][1008:1010];prior=[.1]*5
    x=matrix(rows,b['profile'],b['fallback'],prior)
    assert x[0,5]==pytest.approx((.5+rows[0][1])/6)
    assert x[1,5]==pytest.approx((.4+rows[0][1]+rows[1][1])/6)
