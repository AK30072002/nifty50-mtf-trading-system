"""The usual range as the league reads it, for every index and stock, against a count of its own from one-minute candles."""
import sys, time, json, collections; sys.path.insert(0,'lg')
import numpy as np
from league import data; from league.data import India; from league.clock import ist, IST
from datetime import datetime, date
i=India('none'); now=time.time(); i.load(now); ks=[k for k,x in i.markets.items() if x['group'] in('index','stock')]; print(len(ks),'markets')
w={}; bad=[]; t0=time.time()
for k in sorted(ks,key=lambda k:(i.markets[k]['group']!='index',k)):
    try: w[k]=i.way(k,now)
    except Exception as e: bad.append((k,type(e).__name__,str(e)[:60]))
    if k=='NIFTY': print('NIFTY known after',round(time.time()-t0,1))
print('seconds',round(time.time()-t0),'none',[k for k,v in w.items() if v is None],'bad',bad[:8],len(bad),'nan',[k for k,v in w.items() if v is not None and np.isnan(v[1]).any()])
for k in('NIFTY','BANKNIFTY','SENSEX','RELIANCE'): print(k,[round(float(v)*100,2) for v in w[k][1][[0,1,2,4,8,12,16,20,25]]])
for k in('NIFTY','RELIANCE'):
    c=i._candles(i.markets[k]['chart'],now,28); by=collections.defaultdict(dict)
    for t,r in c.items(): d=ist(t); by[d.date()][(d.hour-9)*60+d.minute-15]=(float(r[1]),float(r[4]))
    ds=sorted(d for d in by if len(by[d])>=300 and d<ist(now).date())[-14:]; print(k,'days',len(ds),ds[0],ds[-1])
    own=[np.mean([abs(by[d][m-1][1]/by[d][0][0]-1) for d in ds if m-1 in by[d]])*100 for m in(15,30,60,120,180,240,300,375)]; print('  by minute',[round(x,2) for x in own])
