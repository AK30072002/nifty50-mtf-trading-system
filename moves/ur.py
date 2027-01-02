"""The usual-range rule in the form the league can trade: bought at a half hour, one fixed stop, one target or the close."""
import sys, numpy as np, pandas as pd
from na import states, LOCAL
def go(a,floor,mult,a_day=2,cost=.0002,last=915):
    a=a.copy(); r=(a.h-a.l); a['k']=(a.m-555)//5; g5=a.groupby(['d','k']).agg(h=('h','max'),l=('l','min')); g5['atr']=(g5.h-g5.l).rolling(14).mean().shift(1); a=a.merge(g5[['atr']],left_on=['d','k'],right_index=True)
    out=[]
    for d,g in a.groupby('d',sort=True):
        if g.sig.isna().all(): continue
        m,c,o,h,l,up,dn,vw,at=(g[x].values for x in('m','c','o','h','l','up','dn','vw','atr')); n=len(m); busy=-1; k=0
        for i in range(n-1):
            s=m[i]+1-555
            if s<30 or s%30 or s>300 or i<=busy or k>=a_day or np.isnan(up[i]): continue
            w=1 if c[i]>up[i] and c[i]>vw[i] else -1 if c[i]<dn[i] and c[i]<vw[i] else 0
            if not w: continue
            e=o[i+1]; edge=max(up[i],vw[i]) if w>0 else min(dn[i],vw[i]); st=max(w*(c[i]-edge),floor*at[i]); tg=mult*st; k+=1; res=None
            for j in range(i+1,n):
                if m[j]>=last: res=w*(c[j]-e); break
                if (w>0 and l[j]<=e-st) or (w<0 and h[j]>=e+st): res=-st; break
                if (w>0 and h[j]>=e+tg) or (w<0 and l[j]<=e-tg): res=tg; break
            if res is None: res=w*(c[-1]-e); j=n-1
            busy=j; out.append((d,w,res/st,res/e*1e4-cost*1e4,st/e*1e4))
    return pd.DataFrame(out,columns=['d','s','r','bp','st'])
if LOCAL:
    H='/home/claude/work/hist/'; a=pd.read_parquet(H+'nf_clean.parquet'); f=pd.read_parquet(H+'fu_clean.parquet')[['d','m','v']]; a=a[['d','m','o','h','l','c']].merge(f,on=['d','m'],how='left').fillna({'v':0}); D={'NIFTY':a[(a.m>=555)&(a.m<930)]}
else:
    import events; events.chain=lambda *a:None
    from exam import rd2; events.rd=rd2; D={}
    for u in('NIFTY','BANKNIFTY','SENSEX'):
        d=events.frame(u,'index'); x=pd.to_datetime(d.index.values.astype('int64')+19800,unit='s'); D[u]=pd.DataFrame(dict(d=x.year*10000+x.month*100+x.day,m=x.hour*60+x.minute,o=d.o.values,h=d.h.values,l=d.l.values,c=d.c.values,v=np.nan_to_num(d.fv.values)))
for u,a in D.items():
    s=states(a)
    for fl,mu in((1.5,2),(1.5,3),(3,2),(3,3),(3,99),(5,2),(5,99)):
        x=go(s,fl,mu); g=x.groupby('d').bp.sum(); y=x.groupby(x.d//10000).bp.mean()
        print(f"{u} stop at least {fl} candles, target {mu}: n {len(x)} won {(x.bp>0).mean():.0%} {x.bp.mean():+.1f} bp t {g.mean()/g.std()*len(g)**.5:+.1f}, in stops {x.r.mean():+.3f}, stop {x.st.median():.0f} bp | "+' '.join(f'{k%100:02d}:{v:+.0f}' for k,v in y.items()))
