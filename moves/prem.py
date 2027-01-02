"""Option premium rules of the reels on NIFTY with premiums worked out from price and VIX. Two clocks: even (time value lost day and night) and session (all lost while the market is open, as the real premiums of the last two months)."""
import numpy as np,pandas as pd,sys
from scipy.special import ndtr
def bs(s,k,t,v,call):
    q=v*np.sqrt(t); d1=np.log(s/k)/q+q/2; c=s*ndtr(d1)-k*ndtr(d1-q); return c if call else c-s+k
def days(path='local'):
    H='/home/claude/work/hist/'; a=pd.read_parquet(H+'nf_clean.parquet'); a=a[(a.m>=555)&(a.m<930)&(a.d>=20101101)]; v=pd.read_parquet(H+'INDIAVIX.parquet')[['d','m','c']].rename(columns={'c':'vx'}); v['d']=v.d.astype(int); v['m']=v.m.astype(int); a=a.merge(v,on=['d','m'],how='left'); a['vx']=a.groupby('d').vx.ffill().bfill()
    return a
def book(a,clock,wd=3):
    """for each day: next expiry at least one day away; a function giving call and put candles for any strike"""
    out=[]; gs=[(d,g) for d,g in a.groupby('d',sort=True) if len(g)>=330]
    for i,(d,g) in enumerate(gs):
        t=pd.Timestamp(str(d)); left=((3 if d<20250901 else 1)-t.weekday())%7 or 7; out.append((d,g,left))
    return out
def candles(g,k,left,clock):
    m=g.m.values; T=(left+(930-m)/1440)/365 if clock=='even' else (left+(930-m)/375)/365; v=np.maximum(g.vx.values,8)/100
    r={}
    for call in(True,False):
        r[call]={x:bs(g[y].values,k,T,v,call) for x,y in(('o','o'),('h','h' if call else 'l'),('l','l' if call else 'h'),('c','c'))}
    return r
def walk(q,i,e,stop,tgt,last,cost):
    """bought at e after minute i; stop first if both in one minute"""
    for j in range(i+1,len(last)):
        if last[j]>=914: return q['c'][j]-e-cost,j
        if stop is not None and q['l'][j]<=stop: return min(stop,q['o'][j])-e-cost,j
        if tgt is not None and q['h'][j]>=tgt: return tgt-e-cost,j
    return q['c'][-1]-e-cost,len(last)-1
