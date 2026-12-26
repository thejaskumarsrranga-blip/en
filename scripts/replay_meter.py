"""Replay synthetic meter readings through the deployed API; dry-run by default."""
import argparse,json,os,time
from datetime import datetime,timedelta,timezone
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from urllib.error import HTTPError,URLError

IST=timezone(timedelta(hours=5,minutes=30))

def build_events(room,mode,start,hours):
    """Stable event IDs support retries. No hardware or metering claims."""
    stamp=start.astimezone(timezone.utc).strftime('%Y%m%dT%H%MZ')
    def eid(i):return f'replay-{room}-{mode}-{stamp}-{i}'
    if mode=='hourly':
        return [{'event_id':eid(i),'ts':(start+timedelta(hours=i)).isoformat(),'kwh':round(.72+(i%5)*.08,3)} for i in range(hours)]
    if mode=='interval':
        return [{'event_id':eid(i),'start_ts':(start+timedelta(minutes=i*15)).isoformat(),'end_ts':(start+timedelta(minutes=(i+1)*15)).isoformat(),'kwh':round(.18+(i%5)*.02,3)} for i in range(hours*4)]
    total=1000.0;events=[]
    for i in range(hours*4+1):
        if i:total=round(total+.18+((i-1)%5)*.02,3)
        events.append({'event_id':eid(i),'ts':(start+timedelta(minutes=i*15)).isoformat(),'total_kwh':total})
    return events

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):return None

def send(url,key,payload):
    req=Request(url.rstrip('/')+'/api/readings/batch',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json','X-Device-Key':key},method='POST')
    for attempt in range(3):
        try:
            with build_opener(NoRedirect()).open(req,timeout=60) as response:return json.load(response)
        except HTTPError as err:
            if err.code not in (429,502,503,504) or attempt==2:
                raise SystemExit(f'API rejected batch (HTTP {err.code}): {err.read(4096).decode(errors="replace")}')
        except (URLError,TimeoutError):
            if attempt==2:raise SystemExit('Network error. Re-run with the same start and room to retry exact event IDs.')
        time.sleep(2**attempt)

def main():
    import re
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--url',default=os.environ.get('EG_REPLAY_URL',''))
    p.add_argument('--room',required=True);p.add_argument('--mode',choices=['hourly','interval','cumulative'],required=True)
    p.add_argument('--start',required=True,help='ISO 8601 start at an IST hour boundary')
    p.add_argument('--hours',type=int,default=2)
    p.add_argument('--send',action='store_true',help='Explicitly send to deployed website (otherwise dry-run)')
    a=p.parse_args()
    if not re.fullmatch(r'[A-Z0-9_-]{1,24}',a.room):p.error('room must be uppercase letters/digits/hyphen/underscore (1–24)')
    if not 1<=a.hours<=24:p.error('hours must be 1–24')
    try:start=datetime.fromisoformat(a.start.replace('Z','+00:00'))
    except ValueError:p.error('invalid start timestamp')
    if start.tzinfo is None:p.error('start requires a timezone offset')
    start=start.astimezone(IST)
    if start.minute or start.second or start.microsecond:p.error('start must align to an IST hour boundary')
    if start+timedelta(hours=a.hours)>datetime.now(IST):p.error('entire replay window must be in the past')
    events=build_events(a.room,a.mode,start,a.hours)
    if not a.send:
        print(json.dumps({'dry_run':True,'room_id':a.room,'mode':a.mode,'events':len(events),'preview':events[:4]},indent=2));return
    u=urlsplit(a.url)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment:p.error('provide a plain HTTPS service origin via --url or EG_REPLAY_URL')
    key=os.environ.get('EG_REPLAY_KEY')
    if not key:p.error('set EG_REPLAY_KEY securely; never pass a key on the command line')
    accepted=duplicates=completed=0
    for i in range(0,len(events),25):
        result=send(a.url,key,{'room_id':a.room,'mode':a.mode,'events':events[i:i+25]})
        accepted+=result['accepted'];duplicates+=result['duplicates'];completed+=result['finalized_hours']
        print(f'Batch {i//25+1}: accepted={result["accepted"]} duplicates={result["duplicates"]} finalized_hours={result["finalized_hours"]}',flush=True)
    print(f'Replay complete: accepted={accepted}, duplicates={duplicates}, finalized rollup hours={completed}.')

if __name__=='__main__':main()
