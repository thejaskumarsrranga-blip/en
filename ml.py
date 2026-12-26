"""Contextual anomaly detection. All time features use the configured IST zone."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline
from sklearn.metrics import precision_recall_fscore_support, confusion_matrix

IST=ZoneInfo('Asia/Kolkata')
FEATURES=['kWh','Hour','Weekend','Deviation','Ratio','Rolling 6 readings']
ROOMS=[('201','Room 201','Hostel A',2,'hostel',.9),('202','Room 202','Hostel A',2,'hostel',1.1),('203','Room 203','Hostel A',2,'hostel',1.0),('204','Room 204','Hostel A',2,'hostel',1.0),('205','Room 205','Hostel A',2,'hostel',1.2),('LAB','Computer Lab','Academic Block',1,'lab',2.0)]

def context(ts):
    local=ts.astimezone(IST)
    return int(local.weekday()>=5),local.hour

def normal(ts,kind,scale,rng):
    weekend,h=context(ts)
    if kind=='lab': base=1.75 if not weekend and 9<=h<18 else .16
    else: base=.28+.65*np.exp(-((h-7)/2.0)**2)+1.15*np.exp(-((h-19)/3.0)**2)+(.16 if weekend and 9<=h<22 else 0)
    return float(round(max(.03,scale*base*rng.lognormal(0,.12)),4))

def dataset(anchor,room,seed=42):
    rng=np.random.default_rng(seed); rows=[]
    for i in range(1440):
        ts=anchor-timedelta(hours=1439-i); k=normal(ts,room[4],room[5],rng); gt=False
        if i>=1008 and rng.random()<.04: k=round(k*rng.uniform(2,7),4); gt=True
        if room[0]=='204' and i>=1392 and 2<=context(ts)[1]<=4: k=2.5; gt=True
        rows.append((ts,k,gt))
    return rows

def baseline(rows):
    groups={}
    for ts,k,*_ in rows: groups.setdefault(context(ts),[]).append(k)
    fallback=max(.03,float(np.median([r[1] for r in rows])))
    return {key:max(.03,float(np.median(v))) for key,v in groups.items()},fallback,{key:max(.05,float(np.std(v))) for key,v in groups.items()}

def features(ts,k,prior,profile,fallback):
    w,h=context(ts); exp=profile.get((w,h),fallback); ratio=k/exp
    return [k,h,w,k-exp,ratio,float(np.mean([*prior[-5:],k]))],exp

def matrix(rows,profile,fallback,prior=()):
    history=list(prior)[-5:]; X=[]
    for ts,k,*_ in rows:
        x,_=features(ts,k,history,profile,fallback); X.append(x); history=(history+[k])[-5:]
    return np.array(X,dtype=float)

def fit(rows,contamination=.02):
    if len(rows)<168: raise ValueError('At least 168 chronological hourly readings are required.')
    p,f,std=baseline(rows); X=matrix(rows,p,f)
    model=make_pipeline(StandardScaler(),IsolationForest(n_estimators=200,contamination=contamination,random_state=42,n_jobs=1,max_samples=256))
    model.fit(X)
    return {'profile':p,'fallback':f,'std':std,'model':model,'count':len(rows),'contamination':contamination}

def classify(bundle,ts,k,prior,guard=1.8):
    if not bundle: return {'expected':None,'ratio':None,'score':None,'flagged':False,'severity':None,'message':'Learning: insufficient historical data.'}
    x,e=features(ts,k,prior,bundle['profile'],bundle['fallback']); ratio=k/e
    score=-float(bundle['model'].decision_function([x])[0]); flagged=score>0 and ratio>=guard
    severity=('high' if ratio>=5 else 'medium' if ratio>=3 else 'low') if flagged else None
    return {'expected':round(e,4),'ratio':round(ratio,4),'score':round(score,6),'flagged':bool(flagged),'severity':severity,'message':f'{k:.2f} kWh vs {e:.2f} expected ({ratio:.1f}×); investigation recommended.' if flagged else 'Within detection criteria.'}

def metric(name,y,pred):
    p,r,f,_=precision_recall_fscore_support(y,pred,average='binary',zero_division=0); tn,fp,fn,tp=confusion_matrix(y,pred,labels=[False,True]).ravel()
    return dict(name=name,precision=round(float(p),4),recall=round(float(r),4),f1=round(float(f),4),tn=int(tn),fp=int(fp),fn=int(fn),tp=int(tp))

def evaluate(series,contamination=.02,guard=1.8):
    truth=[]; predictions={n:[] for n in ['Fixed threshold','Room-hour Z-score','Raw Isolation Forest','Contextual Isolation Forest']}; sensitivity={str(c):[] for c in [.01,.02,.05,.1]}
    for rows in series:
        split=len(rows)*7//10; train,test=rows[:split],rows[split:]; b=fit(train,contamination); p,f,std=b['profile'],b['fallback'],b['std']; X=matrix(test,p,f,[r[1] for r in train[-5:]])
        y=[bool(r[2]) for r in test]; truth.extend(y); k=X[:,0]; ratios=X[:,4]
        raw=IsolationForest(n_estimators=100,contamination=contamination,random_state=42,n_jobs=1).fit(np.array([[r[1]] for r in train]))
        predictions['Fixed threshold'].extend(k>2); predictions['Room-hour Z-score'].extend([(v-p.get(context(t),f))/std.get(context(t),.1)>3 for t,v,*_ in test]); predictions['Raw Isolation Forest'].extend(raw.predict(k.reshape(-1,1))==-1); predictions['Contextual Isolation Forest'].extend((b['model'].predict(X)==-1)&(ratios>=guard))
        trainX=matrix(train,p,f)
        for c in sensitivity:
            m=IsolationForest(n_estimators=100,contamination=float(c),random_state=42,n_jobs=1).fit(trainX)
            sensitivity[c].extend((m.predict(X)==-1)&(ratios>=guard))
    return {'methods':[metric(n,truth,v) for n,v in predictions.items()], 'sensitivity':[dict(contamination=float(c),**metric('Contextual',truth,v)) for c,v in sensitivity.items()], 'samples':len(truth),'positives':sum(truth),'train_fraction':.7,'guard':guard,'contamination':contamination,'features':FEATURES,'note':'Chronological 70/30 split. Synthetic injected high-usage labels; not real fault accuracy. Sensitivity uses 100-tree models.'}
