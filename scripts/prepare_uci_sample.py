"""Prepare the bundled UCI reference: longest contiguous run, capped at 60 days.
Use official archive, not generated or imputed data. The benchmark injects
synthetic spikes into held-out observations only; original CSV stays unchanged.
"""
import argparse,csv,hashlib,io,json,math,sys,zipfile
from pathlib import Path
from datetime import datetime,timedelta
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from ml import IST,evaluate

DOI='10.24432/C58K54'
DOWNLOAD='https://archive.ics.uci.edu/static/public/235/individual+household+electric+power+consumption.zip'
SOURCE_SHA256='9f84b46ade8a2d8e1286ec4b2b6c2987a45a755c59f263be3b3b3d10dfbda3ff'
HOURS=1440

def complete_hours(stream):
    """Preserve original local wall-clock hour; reject incomplete/duplicate minutes."""
    current=None; values={}; invalid=False
    for row in csv.DictReader(stream,delimiter=';'):
        try:
            day,month,year=map(int,row['Date'].split('/')); h,m,sec=map(int,row['Time'].split(':')); t=datetime(year,month,day,h,m,sec)
        except (KeyError,ValueError): continue
        hour=t.replace(minute=0,second=0)
        if current!=hour:
            if current is not None and len(values)==60 and not invalid:
                yield current,round(sum(values.values())/60,8)
            current=hour;values={};invalid=False
        try:
            kw=float(row['Global_active_power'])
        except (ValueError,KeyError): invalid=True;continue
        if not math.isfinite(kw) or kw<0 or t.second or t.minute in values: invalid=True;continue
        values[t.minute]=kw
    if current is not None and len(values)==60 and not invalid: yield current,round(sum(values.values())/60,8)

def first_contiguous(hours,count=HOURS):
    run=[];best=[]
    for t,k in hours:
        if run and t-run[-1][0]!=timedelta(hours=1):
            if len(run)>len(best):best=run
            run=[]
        run.append((t,k))
        if len(run)==count:return run
    if len(run)>len(best):best=run
    if len(best)<240: raise ValueError('Fewer than 240 contiguous complete hours')
    return best

def benchmark(rows):
    rng=np.random.default_rng(42);split=len(rows)*7//10
    # Map the *wall-clock* hour into the existing IST feature extractor. This
    # is a context-only representation, not a conversion of French timestamps.
    eval_rows=[]
    for i,(t,k) in enumerate(rows):
        positive=i>=split and rng.random()<.04
        eval_rows.append((t.replace(tzinfo=IST),k*float(rng.uniform(2,7)) if positive else k,positive))
    result=evaluate([eval_rows])
    result['note']='Measured household background, synthetic 2–7× spikes in held-out hours. Unlabelled naturally unusual observations may exist; this is not validated real fault accuracy. French local hour preserved for context.'
    result['seed']=42
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('archive',type=Path);parser.add_argument('--output',type=Path,default=ROOT/'data');a=parser.parse_args()
    digest=hashlib.sha256(a.archive.read_bytes()).hexdigest()
    if digest!=SOURCE_SHA256:raise ValueError('Official archive SHA-256 differs. Verify provenance before updating the pinned checksum.')
    with zipfile.ZipFile(a.archive) as z:
        with z.open('household_power_consumption.txt') as f:
            rows=first_contiguous(complete_hours(io.TextIOWrapper(f,encoding='utf-8')))
    a.output.mkdir(parents=True,exist_ok=True);out=a.output/'uci_hourly.csv'
    with out.open('w',newline='',encoding='utf-8') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['source_local_hour','kwh'])
        w.writerows((t.isoformat(timespec='minutes'),f'{k:.8f}') for t,k in rows)
    meta={'title':'Individual Household Electric Power Consumption','authors':'Georges Hebrail and Alice Berard (2006)','doi':DOI,'url':'https://doi.org/'+DOI,'license':'CC BY 4.0','license_url':'https://creativecommons.org/licenses/by/4.0/','archive_url':DOWNLOAD,'archive_sha256':digest,'csv_sha256':hashlib.sha256(out.read_bytes()).hexdigest(),'hours':len(rows),'start':rows[0][0].isoformat(timespec='minutes'),'end':rows[-1][0].isoformat(timespec='minutes'),'time_zone':'Source local wall-clock time (Sceaux, France; no UTC conversion)','aggregation':'First contiguous run of 1,440 complete hourly bins, or longest run if shorter; sum of 60 minute-average kW values / 60 = kWh. No imputation.','metrics':benchmark(rows)}
    (a.output/'uci_evaluation.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
    print(json.dumps(meta,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
