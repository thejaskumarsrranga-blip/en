"""Domain rules for meter protocols, independent of Flask and PostgreSQL."""
from datetime import datetime,timedelta,timezone
from dataclasses import dataclass
import hashlib,hmac,json,math,re,secrets
from ml import IST

MODES=('hourly','interval','cumulative')
MAX_BATCH=100
MAX_KWH=100000
MAX_COUNTER=1000000000000
ID_RE=re.compile(r'^[A-Za-z0-9._:-]{1,80}$')
ROOM_RE=re.compile(r'^[A-Z0-9_-]{1,24}$')

class MeterError(ValueError):
    def __init__(self,message,status=400):
        super().__init__(message);self.status=status

def finite_number(value,minimum,maximum,label='value'):
    if isinstance(value,bool):raise MeterError(f'{label} must be numeric.')
    try: value=float(value)
    except (TypeError,ValueError,OverflowError):raise MeterError(f'{label} must be numeric.')
    if not math.isfinite(value) or not minimum<=value<=maximum:raise MeterError(f'{label} must be between {minimum} and {maximum}.')
    return 0.0 if value==0 else value

def room_id(value):
    if not isinstance(value,str) or not ROOM_RE.fullmatch(value):raise MeterError('room_id must be 1–24 uppercase letters, digits, hyphens or underscores.')
    return value

def parse_timestamp(value,*,hourly=False,now=None,minute_aligned=True):
    if not isinstance(value,str) or len(value)>50:raise MeterError('Use an ISO 8601 timestamp with timezone offset.')
    try:t=datetime.fromisoformat(value.replace('Z','+00:00'))
    except ValueError:raise MeterError('Use an ISO 8601 timestamp with timezone offset.')
    if t.tzinfo is None or t.utcoffset() is None:raise MeterError('Timestamp must include a timezone offset.')
    if minute_aligned and (t.second or t.microsecond):raise MeterError('Timestamp must be aligned to a whole minute.')
    try:
        if hourly and t.minute!=0 and t.astimezone(IST).minute!=0:raise MeterError('Hourly timestamp must align to an hour in its source timezone or IST.')
        t=t.astimezone(timezone.utc)
    except MeterError:raise
    except (OverflowError,ValueError):raise MeterError('Timestamp is outside the supported range.')
    if minute_aligned and (t.second or t.microsecond):raise MeterError('Timestamp must align to a whole UTC minute.')
    if t<(datetime(1970,1,1,tzinfo=timezone.utc)):raise MeterError('Timestamp is outside the supported range (1970 onward).')
    if t>(now or datetime.now(timezone.utc))+timedelta(minutes=5):raise MeterError('Future timestamps are not accepted.')
    return t

def hour_start(ts):
    return ts.astimezone(IST).replace(minute=0,second=0,microsecond=0).astimezone(timezone.utc)

def within_hour(start,end):
    return start<end and end<=hour_start(start)+timedelta(hours=1)

@dataclass(frozen=True)
class MeterEvent:
    event_id:str
    mode:str
    observed_at:datetime
    start:datetime|None=None
    end:datetime|None=None
    energy:float|None=None
    counter:float|None=None
    reset:bool=False

    def digest(self):
        d={'mode':self.mode,'observed_at':self.observed_at.isoformat(),'start':self.start.isoformat() if self.start else None,'end':self.end.isoformat() if self.end else None,'energy':self.energy,'counter':self.counter,'reset':self.reset}
        return hashlib.sha256(json.dumps(d,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()

def normalize_event(mode,data,now=None):
    now=now or datetime.now(timezone.utc)
    if mode not in MODES:raise MeterError('mode must be hourly, interval or cumulative.')
    if not isinstance(data,dict):raise MeterError('Each event must be a JSON object.')
    event_id=data.get('event_id')
    if not isinstance(event_id,str) or not ID_RE.fullmatch(event_id):raise MeterError('event_id must be 1–80 letters, digits, dots, underscores, hyphens or colons.')
    if mode=='hourly':
        ts=parse_timestamp(data.get('ts'),hourly=True,now=now)
        return MeterEvent(event_id,mode,ts,energy=finite_number(data.get('kwh'),0,MAX_KWH,'kwh'))
    if mode=='interval':
        start=parse_timestamp(data.get('start_ts'),now=now);end=parse_timestamp(data.get('end_ts'),now=now)
        if end>now:raise MeterError('Interval must already have ended.')
        if end-start<timedelta(minutes=1) or not within_hour(start,end):raise MeterError('Interval must be at least one minute and stay within one IST hour (end at the hour boundary is allowed).')
        return MeterEvent(event_id,mode,end,start,end,finite_number(data.get('kwh'),0,MAX_KWH,'kwh'))
    ts=parse_timestamp(data.get('ts'),now=now)
    if ts>now:raise MeterError('Counter timestamp must not be in the future.')
    reset=data.get('reset',False)
    if not isinstance(reset,bool):raise MeterError('reset must be a JSON boolean.')
    return MeterEvent(event_id,mode,ts,counter=finite_number(data.get('total_kwh'),0,MAX_COUNTER,'total_kwh'),reset=reset)

def normalize_batch(mode,events,now=None):
    if not isinstance(events,list) or not 1<=len(events)<=MAX_BATCH:raise MeterError(f'events must contain 1–{MAX_BATCH} objects.')
    now=now or datetime.now(timezone.utc)
    result=[]
    for i,e in enumerate(events):
        try:result.append(normalize_event(mode,e,now))
        except MeterError as err:raise MeterError(f'Event {i+1}: {err}',err.status) from err
    # Incoming events may be unordered. Exact retries retain their stable event IDs.
    return sorted(result,key=lambda e:e.observed_at)

def counter_segment(previous_ts,previous_total,event):
    """No energy fabrication: baseline, reset, or boundary gaps never form segments."""
    if previous_ts is None:return 'baseline',None
    if event.observed_at<=previous_ts:raise MeterError('Cumulative readings must advance in time; retry with original event_id or send new samples in chronological order.',409)
    if event.reset:return 'reset',None
    if event.counter<previous_total:raise MeterError('Counter decreased. Submit an explicit reset=true event to establish a new baseline.',409)
    if not within_hour(previous_ts,event.observed_at):return 'gap',None
    energy=round(event.counter-previous_total,8)
    if energy>MAX_KWH:raise MeterError('Counter difference exceeds the interval energy limit.')
    return 'segment',(previous_ts,event.observed_at,energy)

def issue_key():
    token='eg_'+secrets.token_urlsafe(32)
    return token,key_digest(token)

def key_digest(token):return hashlib.sha256(token.encode()).hexdigest()

def matches_key(cfg,provided,legacy_key):
    if not isinstance(provided,str) or not provided or len(provided)>256:return False
    if cfg['key_state']=='active':
        return hmac.compare_digest(cfg['key_hash'] or '',key_digest(provided))
    if cfg['key_state']=='legacy' and cfg['mode']=='hourly':
        return bool(legacy_key) and hmac.compare_digest(provided.encode(),legacy_key.encode())
    return False

def coverage_state(seconds):
    if not 0<=seconds<=3600:raise MeterError('Interval coverage exceeds one hour.',409)
    return 'complete' if seconds==3600 else 'partial'
