"""Run separately on the official UCI household_power_consumption.txt file.
Treat measured kW as interval-average power, sum kW/60 into complete hours.
Use the longest contiguous period (up to 180 days), preserving source wall-clock
hour in an artificial IST offset for the shared context extractor. Inject high
consumption only into held-out hours. This is NOT labelled real appliance faults.
"""
import argparse,csv,json,sys
from pathlib import Path
from datetime import datetime,timedelta
from collections import defaultdict
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from ml import IST,evaluate

def main():
    p=argparse.ArgumentParser();p.add_argument('input');p.add_argument('--output',default='docs/uci-results.json');a=p.parse_args()
    bins=defaultdict(dict)
    with open(a.input,encoding='utf-8-sig') as f:
        for row in csv.DictReader(f,delimiter=';'):
            try:
                t=datetime.strptime(row['Date']+' '+row['Time'],'%d/%m/%Y %H:%M:%S');kw=float(row['Global_active_power'])
            except (ValueError,KeyError): continue
            if np.isfinite(kw) and kw>=0: bins[t.replace(minute=0,second=0)][t.minute]=kw
    rows=sorted((t.replace(tzinfo=IST),sum(v.values())/60,False) for t,v in bins.items() if len(v)==60)
    runs=[];current=[]
    for r in rows:
        if current and r[0]-current[-1][0]!=timedelta(hours=1): runs.append(current);current=[]
        current.append(r)
    if current:runs.append(current)
    if not runs:raise ValueError('No complete hours found')
    rows=max(runs,key=len)[-4320:]
    if len(rows)<240:raise ValueError('Insufficient contiguous complete hours')
    rng=np.random.default_rng(42);split=len(rows)*7//10
    rows=[(t,k*float(rng.uniform(2,7)),True) if i>=split and rng.random()<.04 else (t,k,False) for i,(t,k,_) in enumerate(rows)]
    result=evaluate([rows]);result.update(source='UCI Individual Household Electric Power Consumption (measured normal background, injected test anomalies)',hours=len(rows),note='Source wall-clock hours preserved; complete hourly energy only. Injected labels do not establish real fault detection; naturally unusual unlabelled points may exist.')
    path=Path(a.output);path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(result,indent=2));print(json.dumps(result,indent=2))
if __name__=='__main__':main()
