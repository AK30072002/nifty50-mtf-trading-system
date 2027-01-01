"""Fall (or rise), then a box, then a breakout that leaves a 15-minute gap; entry on the return into the gap. Both directions."""
import numpy as np, pandas as pd
def candles(t,o,h,l,c,day,step=900,open_s=0):
    b=(t-open_s)//step; cut=np.r_[0,np.flatnonzero(np.diff(b))+1]; end=np.r_[cut[1:],len(t)]
    return dict(i0=cut,i1=end,o=o[cut],h=np.maximum.reduceat(h,cut),l=np.minimum.reduceat(l,cut),c=c[end-1],d=day[cut])
def atr(k,same):
    pc=np.r_[k['c'][0],k['c'][:-1]]; tr=np.where(same,np.maximum(k['h'],pc)-np.minimum(k['l'],pc),k['h']-k['l']); return pd.Series(tr).ewm(alpha=1/14,adjust=False).mean().values
def find(t,o,h,l,c,day,cont=False,open_s=0,nmin=8,nmax=30,W=3.,L=4.,gap=.1,body=.8,need_leg=True,need_gap=True):
    k=candles(t,o,h,l,c,day,900,open_s); n=len(k['c']); same=np.r_[False,k['d'][1:]==k['d'][:-1]] if not cont else np.ones(n,bool); A=atr(k,same); H,Lo,C,O=k['h'],k['l'],k['c'],k['o']; out=[]
    for j in range(60,n-1):
        a=A[j-1]
        if not a>0: continue
        for s in (1,-1):
            if s*(C[j]-O[j])<body*a: continue
            g=(Lo[j+1]-H[j-1]) if s>0 else (Lo[j-1]-H[j+1])
            if need_gap and (g<gap*a or (not cont and (k['d'][j+1]!=k['d'][j] or k['d'][j-1]!=k['d'][j]))): continue
            # the longest quiet box that ends before the breakout candle
            hi=np.maximum.accumulate(H[j-1:j-1-nmax:-1]); lo=np.minimum.accumulate(Lo[j-1:j-1-nmax:-1]); m=int((hi-lo<=W*a).sum())
            if m<nmin: continue
            bh,bl=hi[m-1],lo[m-1]
            if s*(C[j]-(bh if s>0 else bl))<=0: continue
            b0=j-m; lead=slice(max(0,b0-30),b0)
            leg=(H[lead].max()-bh)/a if s>0 else (bl-Lo[lead].min())/a
            if need_leg and leg<L: continue
            out.append(dict(j=j,s=s,a=a,bh=bh,bl=bl,m=m,leg=leg,gap=g/a,top=Lo[j+1] if s>0 else H[j+1],bot=H[j-1] if s>0 else Lo[j-1],known=k['i1'][j+1],brk=k['i1'][j],day=k['d'][j]))
    return k,A,pd.DataFrame(out)
def zone(k,A,j,s,p):
    """the near edge of the next open 15-minute gap against us"""
    H,Lo,C=k['h'],k['l'],k['c']; best=None
    for x in range(max(1,j-150),j-1):
        if s>0: lo,hi=H[x+1],Lo[x-1]
        else: lo,hi=H[x-1],Lo[x+1]
        if hi-lo<=.1*A[x]: continue
        z=C[x+2:j+1]
        if ((z>hi) if s>0 else (z<lo)).any(): continue
        e=lo if s>0 else hi
        if s*(e-p)>0 and (best is None or s*(e-best)<0): best=e
    return best
def trade(t,o,h,l,c,day,k,A,r,entry='top',target='zone',stop='box',hold=1,wait=180,close_m=None,mins=None,cost=0.):
    s=r.s; E={'top':r.top,'mid':(r.top+r.bot)/2,'bot':r.bot}.get(entry); i=int(r.known); n=len(t)
    S=(r.bl-.1*r.a if s>0 else r.bh+.1*r.a) if stop=='box' else (r.bot-s*.5*r.a)
    if entry=='break': i=int(r.brk); 
    if i>=n: return None
    if entry=='break': e=o[i]
    else:
        e=None
        for x in range(i,min(n,i+wait)):
            if day[x]!=day[i] and hold==1: break
            if s*(( l[x] if s>0 else h[x])-E)<=0: e=E if s*(o[x]-E)>0 else o[x]; i=x; break
            if s*((h[x] if s>0 else l[x])-E)>6*r.a: return None
        if e is None: return None
    if mins is not None and close_m and mins[i]>=close_m-20: return None
    R=s*(e-S)
    if R<=.3*r.a: return None
    T=zone(k,A,int(r.j)+(0 if entry=='break' else 1),s,e) if target in('zone','zone2') else None
    if target=='zone' and (T is None or s*(T-e)<1.0*R): T2=e+s*2*R if T is None else None
    else: T2=None
    if target=='zone' and T is not None and s*(T-e)<1.0*R: return None
    T=T if T is not None else e+s*(2 if target=='zone' else float(target))*R
    peak=0.; d0=day[i]; days=1
    for x in range(i+1,min(n,i+2400)):
        if day[x]!=day[x-1]: days+=1
        if days>hold: return s*(c[x-1]-e)/R-cost/R,'day',R,s*(T-e)/R,i
        if s*((l[x] if s>0 else h[x])-S)<=0:
            q=o[x] if s*(o[x]-S)<0 else S; return s*(q-e)/R-cost/R,'stop',R,s*(T-e)/R,i
        if s*((h[x] if s>0 else l[x])-T)>=0: return s*(T-e)/R-cost/R,'target',R,s*(T-e)/R,i
        if hold==1 and close_m and mins[x]>=close_m: return s*(c[x]-e)/R-cost/R,'day',R,s*(T-e)/R,i
    return None
