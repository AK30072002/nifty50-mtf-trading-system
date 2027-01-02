"""Reel the_disciplined_trader_2026: three candles leave a gap, the third closes beyond the second. Third candle strong: wait at the order block. Third candle a doji: wait at the gap. Stop behind the order block, target two stops."""
import numpy as np,pandas as pd,glob,os,sys
H='/home/claude/work/hist/'
def load(p):
    a=pd.read_parquet(p)
    if 's' in a: x=pd.to_datetime(a.s+19800,unit='s'); a=pd.DataFrame(dict(d=x.dt.year*10000+x.dt.month*100+x.dt.day,m=x.dt.hour*60+x.dt.minute,o=a.open,h=a.high,l=a.low,c=a.close))
    return a[(a.m>=555)&(a.m<930)][['d','m','o','h','l','c']].sort_values(['d','m'])
def run(a,tf,name):
    a=a.assign(k=(a.m-555)//tf); b=a.groupby(['d','k'],sort=True).agg(o=('o','first'),h=('h','max'),l=('l','min'),c=('c','last'),n=('m','size')).reset_index()
    O,Hh,L,C,D,K=(b[x].values for x in 'ohlcdk'); rng=(b.h-b.l).rolling(14).mean().shift(1).values
    md,mm,mh,ml,mc=(a[x].values for x in('d','m','h','l','c')); start=pd.Series(np.arange(len(a)),index=pd.MultiIndex.from_arrays([a.d,a.m])); R=[]
    pos={}; 
    for i,(d,m) in enumerate(zip(md,mm)): pos[(d,m)]=i
    end=np.r_[np.flatnonzero(np.diff(md)),len(md)-1]; endof=end[np.searchsorted(end,np.arange(len(md)))]
    for i in range(15,len(C)):
        if D[i]!=D[i-2] or np.isnan(rng[i]) or rng[i]<=0: continue
        for w in(1,-1):
            # w=1 up: candle 1 red, gap between its high and the low of candle 3
            if w>0: gap=L[i]-Hh[i-2]; beyond=C[i]>Hh[i-1]
            else: gap=L[i-2]-Hh[i]; beyond=C[i]<L[i-1]
            if gap<.1*rng[i] or not beyond or w*(C[i-2]-O[i-2])>=0: continue
            body=abs(C[i]-O[i])/max(Hh[i]-L[i],1e-9); kind='strong' if body>=.7 and Hh[i]-L[i]>=rng[i] else 'doji' if body<=.35 else 'other'
            s=pos.get((D[i],555+(K[i]+1)*tf))
            if s is None or mm[s]>840: continue
            e0=endof[s]; stop=(L[i-2] if w>0 else Hh[i-2])-w*.05*rng[i]
            for entry,p in(('gap',L[i] if w>0 else Hh[i]),('block',Hh[i-2] if w>0 else L[i-2])):
                st=w*(p-stop)
                if st<.5*rng[i]: continue
                f=None; lim=min(e0,s+tf*12); seg=(ml[s:lim+1]<=p) if w>0 else (mh[s:lim+1]>=p)
                if not seg.any(): continue
                f=s+int(seg.argmax()); tg=p+w*2*st
                hi,lo=mh[f:e0+1],ml[f:e0+1]; S=(lo<=stop) if w>0 else (hi>=stop); T=(hi>=tg) if w>0 else (lo<=tg); T[0]=False
                a1=int(S.argmax()) if S.any() else 10**9; b1=int(T.argmax()) if T.any() else 10**9
                r=-1. if a1<=b1 and a1<10**9 else 2. if b1<10**9 else w*(mc[e0]-p)/st
                R.append((D[i],w,kind,entry,r,st/p*1e4))
    return pd.DataFrame(R,columns=['d','w','kind','entry','r','stop']).assign(name=name)
def say(t,x):
    for (k,e),z in x.groupby(['kind','entry']):
        g=z.groupby('d').r.sum(); n=len(z); se=((z.r-z.r.mean()).groupby(z.d).sum()**2).sum()**.5/n; print(f"{t} third candle {k:6s} entry at {e:5s}: {n:6d} filled, won {(z.r>0).mean():.0%}, {z.r.mean():+.3f} (±{2*se:.3f}) stops before costs, stop {z.stop.median():.0f} bp")
