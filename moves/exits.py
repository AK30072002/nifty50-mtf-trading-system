"""The same entries, different ways out, in premium after all costs. Results in units of the planned loss (1.0 = the money at risk)."""
from base import *
import warnings; warnings.filterwarnings("ignore")
from scipy.special import ndtr
E=pd.read_csv('ev.csv.gz'); E['d']=day(E.t).date.astype(str)
YEAR=365*86400.
def bs(s,k,t,v,call):
    q=v*np.sqrt(np.maximum(t,60)/YEAR); d=np.log(s/k)/q+q/2
    c=s*ndtr(d)-k*ndtr(d-q); return c if call else c-s+k
def charges(p,worth,lots): return 20*1.18                                            # fixed part per order; the rest as a share below
SH=(0.0003613*1.18+0.00003, 0.0003613*1.18+0.0015)                                   # buy, sell: share of the option money
SPR={'index':.0015,'stock':.009}                                                     # half the gap between buyer and seller
LOT={'NIFTY':65,'BANKNIFTY':30}
POL={'wait for 2 stops':dict(),'near target 0.7':dict(tg=.7),'stop follows price':dict(tr=1.),
 'lock: from +0.5, give back 1/3':dict(a=.5,g=1/3),'lock: from +0.5, give back 1/2':dict(a=.5,g=.5),'lock: from +0.3, give back 1/2':dict(a=.3,g=.5),'lock: from +0.8, give back 1/3':dict(a=.8,g=1/3),'lock: from +1, give back 1/4':dict(a=1.,g=.25),
 'even at +0.5, then target':dict(be=.5),'lock +0.5 1/3, out after 10 min without +0.2':dict(a=.5,g=1/3,tm=10,tn=.2),'target, out after 10 min without +0.2':dict(tm=10,tn=.2),'lock +0.5 1/3, no target':dict(a=.5,g=1/3,tg=99),'lock +1 1/3, no target':dict(a=1.,g=1/3,tg=99),'out after 15 min':dict(mx=15),'out after 30 min':dict(mx=30)}
ST=1.5
def walk(P,S,s,e,A,p0,risk,cost,po):
    """P: premium o,h,l,c per minute (adverse first); S: spot h,l,c; gives the exit premium"""
    o,h,l,c=P; n=len(c); tg=po.get('tg',2.); stop=e-s*ST*A; peak=0.; mx=min(n,po.get('mx',120))
    for i in range(mx):
        sh,sl,sc=S[0][i],S[1][i],S[2][i]; bad,good=(sl,sh) if s>0 else (sh,sl)
        lv=-1e9
        if 'a' in po and peak>=po['a']*risk: lv=p0+peak*(1-po['g'])
        if 'be' in po and peak>=po['be']*risk: lv=p0+cost
        if lv>-1e9 and l[i]<=lv: return min(lv,o[i]),'lock',peak
        if s*(bad-stop)<=0: return None,(i,stop),peak
        if s*(good-e)>=tg*ST*A: return None,(i,e+s*tg*ST*A),max(peak,h[i]-p0)
        peak=max(peak,h[i]-p0)
        if 'tr' in po: stop=max(stop,good-po['tr']*ST*A) if s>0 else min(stop,good+po['tr']*ST*A)
        if 'tm' in po and i+1==po['tm'] and peak<po['tn']*risk: return c[i],'slow',peak
    return c[mx-1],'time',peak
def run(u,X,mode,real=None):
    S=rd(f'S_{u}'); m=(S.index.values+19800)%86400//60; S=S[(m>=555)&(m<920)]; t=S.index.values.astype('int64'); D=(t+19800)//86400; g='index' if u in LOT else 'stock'
    o,h,l,c=(S[x].values for x in 'ohlc'); dc=pd.Series(c).groupby(D).last(); rv=np.log(dc).diff().rolling(20,min_periods=8).std()*np.sqrt(250)*1.1; rv=rv.shift(1).bfill()
    pos={x:i for i,x in enumerate(t)}; out=[]
    for r in X.itertuples():
        i=pos.get(r.t); 
        if i is None or i+3>=len(t) or D[i+1]!=D[i]: continue
        j=i+1; k=min(len(t),j+120); k=j+np.searchsorted(D[j:k],D[i],side='right'); s=r.s; e=o[j]; A=r.A; call=s>0
        sp=SPR[g]
        if mode=='calc':
            v=float(np.clip(rv.get(D[i],.12),.09,.5)); K=round(e/50)*50 if u=='NIFTY' else round(e/100)*100; left=4*86400.; tt=left-(t[j:k]-t[j]); f=lambda x:bs(x,K,tt,v,call)
            hi,lo=(h,l) if call else (l,h); P=(f(o[j:k]),f(hi[j:k]),f(lo[j:k]),f(c[j:k])); at=lambda n,x: float(bs(x,K,left-60*n,v,call))
        else:
            ks=sorted({a for a,b in real},key=lambda a:abs(a-e)); O=None
            for K in ks[:3]:
                q=real.get((K,'CE' if call else 'PE'))
                if q is None: continue
                q=q.reindex(t[j:k]); 
                if q.c.notna().mean()>.9 and np.isfinite(q.o.iat[0]) and np.isfinite(q.o.iat[1]): O=q; break
            if O is None: continue
            cc=O.c.ffill(); P=(O.o.fillna(cc).values,O.h.fillna(cc).values,O.l.fillna(cc).values,cc.values); v=.14
            base=P[3]; at=lambda n,x: float(np.clip(x_at(P,(h[j:k],l[j:k],c[j:k]),n,x,s),.05,None))
        p0=P[0][0]*(1+sp)
        dl=abs(float(bs(e+1,K,4*86400. if mode=='calc' else max(86400.,1769335800-0-t[j]) if False else 20*86400.,v,call)-bs(e-1,K,4*86400. if mode=='calc' else 20*86400.,v,call))/2)
        risk1=dl*ST*A+p0*2*sp
        worth=LOT.get(u) or max(1,round(700000/e)); lots=max(1,min(int(2500/(risk1*worth)),int(45000/(p0*worth)) or 1)); 
        fee=lambda p,b: 20*1.18/(worth*lots)+p*SH[0 if b else 1]
        cost=fee(p0,True)+fee(p0,False)+p0*sp; risk=risk1+fee(p0,True)+fee(p0,False)
        row=[r.Index]
        for nm,po in POL.items():
            x,why,pk=walk(P,(h[j:k],l[j:k],c[j:k]),s,e,A,p0,risk,cost,po)
            if x is None: n,sx=why; x=at(n,sx)
            x=max(.05,x*(1-sp)); net=x-p0-fee(p0,True)-fee(x,False); row+=[net/risk,pk/risk]
        out.append(row)
    return pd.DataFrame(out,columns=['i']+[f'{a}|{b}' for a in POL for b in('r','pk')]).set_index('i')
def x_at(P,S,n,x,s):
    """real premium at the moment the spot touched x inside minute n: between the minute's ends, by where x lies in the spot's range"""
    o,h,l,c=P; sh,sl,sc=S; w=(x-sl[n])/(sh[n]-sl[n]) if sh[n]>sl[n] else .5; w=min(1,max(0,w)); w=w if s>0 else 1-w
    return l[n]+w*(h[n]-l[n])
def table(R,title):
    if len(R)<5: print(title,len(R)); return
    print(f'\n## {title}: {len(R)} trades'); 
    for nm in POL:
        r,pk=R[nm+'|r'],R[nm+'|pk']; gb=((pk>=.5)&(r<0)).mean()
        print(f'{nm:46s} avg {r.mean():+.3f} (±{r.std()/len(r)**.5:.3f}) won {(r>0).mean():.0%} gain of 0.5+ lost again {gb:.0%} best tenth {r.nlargest(max(1,len(r)//10)).mean():+.2f}')
if __name__=='__main__':
    T0=time.time(); rng=np.random.default_rng(1); C=[]
    for u in ('NIFTY','BANKNIFTY'):
        X=E[E.u==u]; R=run(u,X,'calc').join(E[['u','d','s','gz','tr','vw','b60','r3','eff']]); C.append(R)
        Z=X.copy(); Z['s']=rng.choice([-1,1],len(Z)); Z['t']=Z.t+60*rng.integers(-25,25,len(Z)); Z.index=range(10**6*(1+(u!='NIFTY')),10**6*(1+(u!='NIFTY'))+len(Z)); Q=run(u,Z,'calc'); Q['u']='rnd '+u; Q['d']=Z.d; C.append(Q)
        print(u,round(time.time()-T0),flush=True)
    C=pd.concat(C); ev=C[~C.u.str.startswith('rnd')]; rn=C[C.u.str.startswith('rnd')]
    for a,b in (('2023-01-01','2024-12-31'),('2025-01-01','2026-12-28')):
        w=lambda R:R[(R.d>=a)&(R.d<=b)]
        table(w(ev),f'calculated premium, all sudden starts {a[:4]} to {b[:4]}'); table(w(rn),f'random entries {a[:4]} to {b[:4]}')
        q=w(ev); table(q[(q.gz==1)],'from a gap zone'); table(q[(q.tr==1)&(q.vw>0)],'with the trend, right side of the average price'); table(q[(q.tr==1)&(q.vw>0)&(q.gz==1)&(q.b60==1)],'trend, gap zone, one-hour high or low broken')
    real=[]
    for u,end in [('NIFTY','2027-01-25'),('BANKNIFTY','2027-01-25')]+[(x,'2027-01-25') for x in 'RELIANCE HDFCBANK ICICIBANK SBIN INFY TCS AXISBANK KOTAKBANK LT ITC'.split()]:
        X=E[(E.u==u)&(E.d>=('2026-11-09' if u in LOT else '2026-12-02'))]; O=opts(u,end); R=run(u,X,'real',O); real.append(R.join(E)); print(u,len(X),len(R),len(O),round(time.time()-T0),flush=True)
    A=pd.concat(real); A['P10']=A.s*(A.mp10-A.mc10); I=A[A.u.isin(LOT)]; B=A[~A.u.isin(LOT)]
    table(I,'REAL premium, NIFTY and Bank NIFTY, 9 Nov to 1 Jan, all'); table(I[I.d<'2026-12-29'],'REAL, without the four days of the arrows'); table(I[I.P10>0],'REAL, OI agrees'); table(I[I.P10<=0],'REAL, OI does not agree'); table(I[(I.P10>0)&(I.gz==1)],'REAL, OI agrees and gap zone'); table(I[(I.s*I.mp10>0)&(I.s*I.mc10<0)],'REAL, puts and calls both agree')
    table(B,'REAL premium, ten stocks, December'); table(B[B.o15>.2],'REAL stocks, fresh positions'); table(B[B.o15<-.1],'REAL stocks, positions closed')
