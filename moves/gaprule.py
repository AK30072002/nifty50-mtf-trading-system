"""The finished rule box_gap, minute by minute, next to the earlier test code."""
import sys, collections; L=len(sys.argv)>1
import numpy as np, pandas as pd
from league.market import Market, Bar
from league import patterns, strategies
from league.strategies import Around
if L:
    d=pd.read_parquet('/home/claude/work/hist/nf_clean.parquet'); d=d[(d.m>=555)&(d.m<930)&(d.d>=sys.argv[1] if isinstance(d.d.iloc[0],str) else (d.m>=555)&(d.m<930)&(pd.to_datetime(d.d.astype(str))>=sys.argv[1]))]
    t=pd.to_datetime(d.d.astype(str)).values.astype('datetime64[s]').astype('int64')+d.m.values*60-19800; V=d[['o','h','l','c']].values.astype(float)
else:
    sys.argv=['x','fresh']; import events; events.chain=lambda *a:None
    from exam import rd2; events.rd=rd2; from base import *
    d=events.frame('NIFTY','index'); d=d[d.index>=T('2025-06-01')]; t=d.index.values.astype('int64'); V=d[['o','h','l','c']].values.astype(float)
wide=[]
m=Market('NIFTY','index'); n=0; last=-1e9; day=None; R=[]; f=lambda x: pd.to_datetime(x+19800,unit='s').strftime('%d %b %Y %H:%M')
for x,v in zip(t,V):
    x=int(x); m.minute(Bar(x,*v,100.)); m.ts=x+60
    if len(m.f15.bars)<50 or x-last<3600: continue
    for p in ((v[2],v[3]) if v[3]>=v[0] else (v[1],v[3])):
        m.price=p; w=len(wide); s=patterns.box_gap(m,Around())
        if s: wide.append(s.stop/m.atr); R.append((x,s.side,p,s.stop/m.atr,s.stop,s.target,s.why)); last=x; break
C=collections.Counter('signal' if r[1]!='none' else 'none' for r in R); print(len(set(t//86400)),'days',C,'stop in 5-min candles',np.round(np.percentile(wide or [0],[10,50,75,90]),1))
for r in R[-14:]: print(f(r[0]),*r[1:])
