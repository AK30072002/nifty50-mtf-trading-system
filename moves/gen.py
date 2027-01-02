"""The setup on 5-minute candles of any market. One clean program for all: days, levels, signs, ways out, calculated option results."""
import numpy as np,pandas as pd
try: from scipy.special import ndtr
except ImportError: ndtr=None
def bs(s,k,t,v,call):
    q=v*np.sqrt(np.maximum(t,1e-9)); d1=np.log(s/k)/q+q/2; c=s*ndtr(d1)-k*ndtr(d1-q); return c if call else c-s+k
def turns(h,l,k):
    n=len(h); out=[]
    for i in range(k,n-k):
        if h[i]==h[i-k:i+k+1].max() and h[i]>h[i-1]: out.append((i,i+k,h[i]))
        if l[i]==l[i-k:i+k+1].min() and l[i]<l[i-1]: out.append((i,i+k,l[i]))
    return out
def prep(b,per4,per1):
    """b: d,k,o,h,l,c,v (5-minute candles; k = number of the candle in its day)"""
    b=b.sort_values(['d','k']).reset_index(drop=True); g=b.groupby('d'); D=g.agg(o=('o','first'),h=('h','max'),l=('l','min'),c=('c','last')).reset_index(); tr=np.maximum(D.h-D.l,np.maximum((D.h-D.c.shift(1)).abs(),(D.l-D.c.shift(1)).abs())); D['atr']=tr.rolling(14).mean().shift(1)
    ix={d:i for i,d in enumerate(D.d.values)}; T=[]
    for w,per,k in((3,None,3),(2,per4,4),(1,per1,4)):
        X=D if per is None else b.assign(p=b.k//per).groupby(['d','p']).agg(h=('h','max'),l=('l','min')).reset_index(); dd=np.array([ix[d] for d in X.d.values]); T+=[(w,dd[a],dd[c]+(per is not None),p) for a,c,p in turns(X.h.values,X.l.values,k)]
    T=np.array(T); do=g.o.transform('first'); pc=D.c.shift(1).values[[ix[d] for d in b.d.values]]; mv=b.c/do-1; sg=mv.abs().groupby(b.k).transform(lambda x:x.rolling(14,min_periods=10).mean().shift(1)); b['tr']=(b.h-b.l).rolling(14).mean().shift(1); b['out']=np.where(b.c>np.maximum(do,pc)*(1+sg),1,np.where(b.c<np.minimum(do,pc)*(1-sg),-1,0)); b['day']=np.sign(mv); b['vr']=b.v/b.groupby('k').v.transform(lambda x:x.rolling(14,min_periods=5).mean().shift(1)); b['left']=(g.c.transform('last')/b.c-1).abs().groupby(b.k).transform(lambda x:x.rolling(20,min_periods=10).mean().shift(1))
    return b,D,T
def levels(T,i,A):
    ok=((T[:,0]==3)&(T[:,2]<i)&(i-T[:,1]<=750))|((T[:,0]==2)&(T[:,2]<=i)&(i-T[:,1]<=90))|((T[:,0]==1)&(T[:,2]<=i)&(i-T[:,1]<=30)); X=T[ok]; X=X[np.argsort(X[:,3])]; p=X[:,3]; out=[]; j=0
    while j<len(p):
        k=j
        while k+1<len(p) and p[k+1]-p[j]<=.35*A: k+=1
        q=X[j:k+1]; w=q[:,0]; out.append((float(np.average(q[:,3],weights=w)),int((w==3).sum()),len(w))); j=k+1
    return out
def setups(b,D,T,lead=None,warm=300,kmin=3,kmax=66,last=71,hold=None,iv=None,dte=None,clock=1/288.,cost=(.008,1.2e-5),name=''):
    """iv: volatility of each day (dict), dte: days to the end of the option for a day, clock: share of a day one 5-minute candle takes from the option's life"""
    O,H,L,C=(b[x].values for x in 'ohlc'); K=b.k.values; tr,out,vr,left,day=(b[x].values for x in('tr','out','vr','left','day')); ld=out if lead is None else lead.reindex(pd.MultiIndex.from_arrays([b.d,b.k])).fillna(0).values; g=b.groupby('d').indices; R=[]; N=len(b)
    for i,d in enumerate(D.d.values):
        if i<warm: continue
        ix=g[d]; A=D.atr.values[i]
        if np.isnan(A): continue
        S=np.array([p for p,n3,n in levels(T,i,A) if n3>=1 and n>=3]); 
        if not len(S): continue
        cp=np.r_[D.c.values[i-1],C[ix][:-1]]; c,o,k=C[ix],O[ix],K[ix]
        for p in S:
            for w in(1,-1):
                for j in np.flatnonzero((w*(cp-p)<=0)&(w*(c-p)>0)&(k>=kmin)&(k<=kmax))[:1]:
                    q=ix[j]; t=tr[q]
                    if not t>0: continue
                    st=min(max(w*(c[j]-p)+.5*t,1.5*t),5*t); nx=w*(S-c[j]); nx=nx[nx>.5*t]; room=(nx.min()-.1*t)/st if len(nx) else 99.
                    e=q+1; z=min(ix[-1] if hold is None else min(q+hold,N-1),N-1); z=z if hold is not None else min(z,ix[np.searchsorted(k,last,side='right')-1])
                    if z-e<2: continue
                    en=O[e]; hi,lo,cl=H[e:z+1],L[e:z+1],C[e:z+1]; fav,adv=(hi-en,en-lo) if w>0 else (en-lo,hi-en); row=[name,d,w,k[j],abs(c[j]-o[j])/t,vr[q],out[q]*w,ld[q]*w,day[q]*w,room,left[q]*c[j]/st,st/en*1e4]
                    def first(x): return int(np.argmax(x)) if x.any() else 10**9
                    a1=first(adv>=st); res={}
                    for tn,Tg in(('3',min(room,3.)*st),('6',min(room,6.)*st),('far',1e9)):
                        b1=first(fav>=Tg); res['fix'+tn]=(-1. if a1<=b1 and a1<10**9 else Tg/st if b1<10**9 else w*(cl[-1]-en)/st)
                    for gg in(.5,1.,1.5,2.):
                        best=np.maximum.accumulate(fav); stop=np.where(best>=gg*st,best-gg*st+.05*st,-st); stop=np.r_[-st,stop[:-1]]
                        for tn,Tg in(('3',min(room,3.)*st),('6',min(room,6.)*st)):
                            a2=first(-adv<=stop); b2=first(fav>=Tg); res[f'st{gg:g}_{tn}']=(stop[a2]/st if a2<=b2 and a2<10**9 else Tg/st if b2<10**9 else w*(cl[-1]-en)/st)
                    if iv is not None:
                        v=iv.get(d); n=len(cl); life=dte(d); T0=life+(1 if clock>1/288.*1.5 else .26)*(1-K[e]/75)
                        k0=en; tt=lambda m:np.maximum(T0-(m+1)*clock,.02)/365; m=np.arange(n); pay=bs(en,k0,T0/365,v,w>0)*(1+cost[0]/2)+cost[1]*en; f=lambda s,m:bs(s,k0,tt(m),v,w>0)*(1-cost[0]/2)-cost[1]*en
                        best_=f(hi if w>0 else lo,m); worst=f(lo if w>0 else hi,m); close=f(cl,m); loss=pay-f(en-w*st,min(6,n-1)); 
                        for tn,Tg in(('3',min(room,3.)*st),('6',min(room,6.)*st)):
                            b1=first(fav>=Tg); x=min(a1,b1); res['ofix'+tn]=((f(en-w*st,a1) if a1<=b1 else f(en+w*Tg,b1)) if x<10**9 else close[-1])-pay
                            for gg in(.5,1.,1.5):
                                top=np.maximum.accumulate(best_); up=top-pay; step=max(.0133*pay,.01); sl=np.where(up>=gg*loss,pay+step+np.floor((up-gg*loss)/step)*step,-1.); sl=np.r_[-1.,sl[:-1]]; a3=first((worst<=sl)&(sl>0)); y=min(a1,b1,a3); res[f'ost{gg:g}_{tn}']=(close[-1] if y>=10**9 else f(en-w*st,a1) if a1==y and a1<=a3 else min(sl[a3],max(f(O[e+a3],a3),worst[a3])) if a3==y and a3<=b1 else f(en+w*Tg,b1))-pay
                        for kk in [x for x in res if x.startswith('o')]: res[kk]/=loss
                    R.append(dict(zip('n d w k body vr out lead day room left st'.split(),row))|res)
    return pd.DataFrame(R)
def s(x,c):
    v=x[c].clip(-2,10); m=v.mean(); se=(((v-m).groupby(x.d).sum())**2).sum()**.5/max(len(x),1); return f'{m:+.3f}±{2*se:.3f}'
def good(x,strict=True): return x[(x.out>0)&(x.lead>0)&(x.body>1)&(x.left>1)&(x.room>1.5)] if strict else x[(x.out>0)&(x.lead>0)&(x.room>1.5)]
def table(t,X,cols):
    if not len(X): print(t,"nothing",flush=True); return
    for nm,x in(('all breaks',X),('range',good(X,False)),('range, strong candle, time',good(X)),('same from 1 hour on',good(X)[lambda q:q.k>=12])):
        if len(x)<15: print(t,nm,len(x)); continue
        print(f"{t} {nm}: {len(x)} trades {x.d.nunique()} days, won {(x[cols[0]]>0).mean():.0%} | "+' '.join(f"{c} {s(x,c)}" for c in cols),flush=True)
