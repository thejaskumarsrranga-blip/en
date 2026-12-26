"""Bundled, immutable UCI reference data. Never inserts into operational Neon tables."""
import csv,json,hashlib
from functools import lru_cache
from pathlib import Path

DATA=Path(__file__).resolve().parent/'data'
CSV=DATA/'uci_hourly.csv'

@lru_cache(maxsize=1)
def reference_data():
    meta=json.loads((DATA/'uci_evaluation.json').read_text(encoding='utf-8'))
    if hashlib.sha256(CSV.read_bytes().replace(b'\r\n',b'\n')).hexdigest()!=meta['csv_sha256']:
        raise RuntimeError('Bundled UCI CSV checksum mismatch')
    with CSV.open(encoding='utf-8',newline='') as f:
        rows=[{'source_local_hour':r['source_local_hour'],'kwh':float(r['kwh'])} for r in csv.DictReader(f)]
    if len(rows)!=meta['hours']:raise RuntimeError('Bundled UCI hourly count mismatch')
    return meta,rows

def summary():
    meta,rows=reference_data()
    return {**meta,'preview':rows[:10],'recent_hours':rows[-24:]}
