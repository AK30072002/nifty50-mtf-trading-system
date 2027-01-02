import sys, time, statistics as st; sys.path.insert(0, 'moves/lg')
import numpy as np
from league.data import India, Crypto
from league.levels import strong
print('@@ maps', flush=True)
now=time.time(); i=India(''); i.load(now); print(len(i.markets),'markets', round(time.time()-now,1),'s')
print('fear', i.fear(time.time()))
bad=[]; n=[]; t0=time.time(); ks=sorted(i.markets,key=lambda k:(i.markets[k]['group']=='stock',k!='NIFTY',k))
show={'NIFTY','BANKNIFTY','SENSEX','CRUDEOIL','NATURALGAS','GOLDM','SILVERM','RELIANCE'}
far=[]
for k in ks:
    try:
        h=i.habit(k,time.time())
    except Exception as x: h=None; bad.append((k,'habit',type(x).__name__,str(x)[:80]))
    try:
        l=i.levels(k,time.time())
    except Exception as x: l=None; bad.append((k,'levels',type(x).__name__,str(x)[:80]))
    if h is None: bad.append((k,'no habit'))
    if l is None: bad.append((k,'no levels')); continue
    s=strong(l[1]); n.append(len(s))
    if k in show:
        rows=i._rows(i.markets[k]['chart'],'days/1',*[__import__('datetime').date.fromordinal(__import__('datetime').date.today().toordinal()-d) for d in (20,1)])
        p=rows[-1][-1]; up=[x for x in s if x[0]>p][:4]; dn=[x for x in s if x[0]<=p][-4:]
        print(k,'close',p,str(rows[-1][0])[:10],'day size',round(l[0],2),f'{l[0]/p:.2%}','levels',len(l[1]),'strong',len(s),'below',dn,'above',up)
        if h: print('   from open %',np.round(h[0][1][[1,4,12,-1]]*100,2),'still to go %',np.round(h[1][1][[0,1,12,-2]]*100,2))
print('time',round(time.time()-t0),'s; strong levels per market',min(n),st.median(n),max(n)); print('bad',len(bad),bad[:20])
c=Crypto(); 
for k in c.markets:
    h=c.habit(k,time.time()); l=c.levels(k,time.time()); s=strong(l[1]); p=c._klines(k,'&limit=1')[0].c
    print(k,p,round(l[0]),len(l[1]),len(s),'below',[x for x in s if x[0]<=p][-3:],'above',[x for x in s if x[0]>p][:3],np.round(h[0][1][[4,48,-1]]*100,2),np.round(h[1][1][[0,30,60,-1]]*100,2))
