"""Same signals; bought and sold at the price of the future (the index itself lags), and with calculated option premiums and both clocks."""
import numpy as np,pandas as pd,glob,os,sys
from scipy.special import ndtr
def bs(s,k,t,v,call):
    q=v*np.sqrt(t); d1=np.log(s/k)/q+q/2; c=s*ndtr(d1)-k*ndtr(d1-q); return c if call else c-s+k
def prepare(nf,U):
    nf=nf.copy(); nf['k']=(nf.m-555)//5; b=nf.groupby(['d','k']).agg(o=('o','first'),h=('h','max'),l=('l','min'),c=('c','last')); X=pd.DataFrame(U).reindex(b.index); n=X.notna().sum(axis=1); b['n']=n; b['upn']=(X>0).sum(axis=1)/n; b['dnn']=(X<0).sum(axis=1)/n
    b['atr']=(b.h-b.l).rolling(14).mean().shift(1); b['mv']=(b.c-b.o)/b.atr; do=b.groupby(level=0).o.transform('first'); b['day']=np.sign(b.c-do); return nf,b
def signals(b,lev=.85,need=25):
    br=pd.Series(np.where((b.upn>=lev)&(b.n>=need),1,np.where((b.dnn>=lev)&(b.n>=need),-1,0)),index=b.index); return br.where(br==b.day,0)
def trade(nf,b,s,src,vx,gap=6,wd=3,floor=1.5,mus=(2,3,99)):
    """src: o,h,l,c arrays of the price that is traded, same rows as nf"""
    O,Hh,L,C=src; Dd,Mm=nf.d.values,nf.m.values; pos={(a,c):i for i,(a,c) in enumerate(zip(Dd,Mm))}; end=np.r_[np.flatnonzero(np.diff(Dd)),len(Dd)-1]; R=[]; last={}
    for (dd,kk),sd in s[s!=0].items():
        if kk<1 or kk>66 or last.get((dd,sd),-99)>=kk-gap: continue
        i=pos.get((dd,555+(kk+1)*5)); r0=b.loc[(dd,kk)]
        if i is None or np.isnan(r0.atr) or np.isnan(O[i]): continue
        last[(dd,sd)]=kk; e=O[i]; st=max(sd*(r0.c-(r0.l if sd>0 else r0.h)),floor*r0.atr); j=end[np.searchsorted(end,i)]; j=min(j,i+int(914-Mm[i])) if Mm[i]<914 else j; hi,lo,cl=Hh[i:j+1],L[i:j+1],C[i:j+1]; S=lo<=e-st if sd>0 else hi>=e+st; a1=int(S.argmax()) if S.any() else 10**9
        t=pd.Timestamp(str(dd)); left=((3 if dd<20250901 else 1)-t.weekday())%7 or 7; v=max(vx[i],8)/100; K=round(e/50)*50
        for mu in mus:
            T=hi>=e+mu*st if sd>0 else lo<=e-mu*st; b1=int(T.argmax()) if T.any() else 10**9; x=min(a1,b1,j-i); p=e-sd*st if a1<=b1 and a1<10**9 else e+sd*mu*st if b1<10**9 else cl[-1]; row=[dd,sd,mu,kk,sd*(p-e)/st,sd*(p-e)/e*1e4,st/e*1e4,x]
            for clock in('even','session'):
                f=(lambda m:(left+(930-m)/1440)/365) if clock=='even' else (lambda m:(left+(930-m)/375)/365); q0=bs(e,K,f(Mm[i]),v,sd>0); q1=bs(p,K,f(Mm[i]+x),v,sd>0); qs=bs(e-sd*st,K,f(Mm[i]+15),v,sd>0); cost=.008*q0+.0009*(q0+q1)+40/65*.3; row.append((q1-q0-cost)/(q0-qs+cost))
            R.append(row)
    return pd.DataFrame(R,columns=['d','s','mu','k','r','bp','st','held','even','session'])
def say(t,R):
    for mu,z in R.groupby('mu'):
        u=z.groupby('d').bp.sum(); se=lambda c:2*((z[c]-z[c].mean()).groupby(z.d).sum()**2).sum()**.5/len(z)
        print(f"{t} target {mu:2d}: {len(z):5d} trades on {z.d.nunique():4d} days, won {(z.r>0).mean():.0%}, {z.r.mean():+.3f} stops, {z.bp.mean():+.1f} bp (t {u.mean()/u.std()*len(u)**.5:+.1f}), stop {z.st.median():.0f} bp, held {z.held.median():.0f} min | as option, costs included: even {z.even.mean():+.3f} (±{se('even'):.3f}), session {z.session.mean():+.3f} (±{se('session'):.3f}), won {(z.session>0).mean():.0%} | session by year "+' '.join(f"{y%100}:{v:+.2f}" for y,v in z.groupby(z.d//10000).session.mean().items()),flush=True)
if __name__=='__main__':
    H_='/home/claude/work/hist/'; nf=pd.read_parquet(H_+'nf_clean.parquet'); nf=nf[(nf.m>=555)&(nf.m<930)&(nf.d>=20170101)][['d','m','o','h','l','c']].reset_index(drop=True)
    fu=pd.read_parquet(H_+'fu_clean.parquet').drop(columns='v').rename(columns={x:'f'+x for x in 'ohlc'}); vx=pd.read_parquet(H_+'INDIAVIX.parquet')[['d','m','c']].rename(columns={'c':'vx'}).astype({'d':int,'m':int}); nf=nf.merge(fu,on=['d','m'],how='left').merge(vx,on=['d','m'],how='left'); nf['vx']=nf.vx.ffill().bfill()
    ALL={}
    for p in sorted(glob.glob(H_+'st_*.parquet')):
        x=pd.read_parquet(p,columns=['s','open','close']); t=pd.to_datetime(x.s+19800,unit='s'); x['d']=t.dt.year*10000+t.dt.month*100+t.dt.day; m=t.dt.hour*60+t.dt.minute; q=(m>=555)&(m<930); x=x[q]; x['k']=(m[q]-555)//5; g=x.groupby(['d','k']); ALL[os.path.basename(p)[3:-8]]=np.sign(g.close.last()-g.open.first())
    big=['HDFCBANK','ICICIBANK','RELIANCE','INFY','BHARTIARTL','LT','ITC','TCS','AXISBANK','SBIN','KOTAKBANK','M&M','BAJFINANCE','HINDUNILVR','SUNPHARMA','MARUTI','NTPC','HCLTECH','TITAN','ULTRACEMCO','TATASTEEL','POWERGRID','ASIANPAINT','ONGC','GRASIM','HINDALCO','TECHM','CIPLA','COALINDIA','JSWSTEEL']
    for nm,U,need in(('45 stocks',ALL,25),('30 largest',{k:ALL[k] for k in big},20)):
        a,b=prepare(nf,U); s=signals(b,.85,need)
        for sn,src in(('index price',[a[x].values for x in 'ohlc']),('future price',[a['f'+x].values for x in 'ohlc'])): say(f'{nm}, {sn},',trade(a,b,s,src,a.vx.values))
    for lev in(.8,.9): say(f'45 stocks, {lev:.0%}, future,',trade(*((lambda q:(q[0],q[1],signals(q[1],lev,25)))(prepare(nf,ALL))),[nf['f'+x].values for x in 'ohlc'],nf.vx.values))
