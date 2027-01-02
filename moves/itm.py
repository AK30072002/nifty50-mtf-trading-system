import numpy as np,pandas as pd
def itm(a):
    R=[]
    for d,g in a.groupby('d',sort=True):
        if len(g)<330: continue
        m,o,h,l,c=(g[x].values for x in 'mohlc'); step=c[0]/500   # 50 points at 25,000
        i0=np.searchsorted(m,559); K=round(c[i0]/step)*step
        done=set()
        for i in range(i0+1,len(m)):
            if m[i]%5!=4 or m[i]>870: continue
            x=(c[i]-K)/step; w=1 if x>=1 else -1 if x<=-1 else 0
            if not w or w in done: continue
            done.add(w); e=o[i+1] if i+1<len(m) else c[i]
            for name,st,tg in(('stop at the strike, to the close',w*(c[i]-K),99),('stop at the strike, target 100 points further',w*(c[i]-K),2*step),('stop 50 points, target 150 points',step,3*step)):
                r=None
                for j in range(i+1,len(m)):
                    if m[j]>=914: r=w*(c[j]-e); break
                    if w*((l[j] if w>0 else h[j])-e)<=-st: r=-st; break
                    if w*((h[j] if w>0 else l[j])-e)>=tg: r=tg; break
                if r is None: r=w*(c[-1]-e)
                R.append((d,w,len(done),m[i],name,r/e*1e4-2,r/st,w*(c[-1]-e)/e*1e4))
    D=pd.DataFrame(R,columns=['d','w','n','m','rule','bp','r','fwd']); D['y']=D.d//10000
    for k,x in D.groupby('rule'):
        for t,z in(('all',x),('first of the day',x[x.n==1]),('until 10:30',x[(x.n==1)&(x.m<=630)])):
            g=z.groupby('d').bp.sum(); print(f"{k} | {t}: {len(z)} trades, won {(z.bp>0).mean():.0%}, {z.bp.mean():+.1f} bp (t {g.mean()/g.std()*len(g)**.5:+.1f}), {z.r.mean():+.2f} stops, years ahead {(z.groupby('y').bp.mean()>0).sum()} of {z.y.nunique()} | since 2019 {z[z.y>=2019].bp.mean():+.1f}")
