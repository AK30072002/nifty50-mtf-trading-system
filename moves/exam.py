"""Clean exam: does it matter who adds or closes positions when price starts to run? NIFTY and Bank NIFTY were used to find the idea, all others were not looked at before."""
import base; from base import *
import warnings; warnings.filterwarnings("ignore")
import events, exits
def rd2(n,cols=('t','o','h','l','c','v','oi')):
    k='2'+n
    if k in base._c: return base._c[k]
    for h in ('hist/','more/'):
        if os.path.exists(h+n+'.csv.gz'):
            d=pd.read_csv(h+n+'.csv.gz',header=None); d.columns=list(cols)[:d.shape[1]]; d=d.drop_duplicates('t').set_index('t').sort_index().astype(float); base._c[k]=d; return d
def opts2(u):
    out={}
    for h in ('hist/','more/'):
        for f in sorted(glob.glob(h+f'O_{u}_2027-01-25_*.csv.gz')):
            m=re.search(r'_(\d+(?:\.\d+)?)_(CE|PE)\.csv',f); d=rd2(os.path.basename(f)[:-7])
            if d is not None and len(d):
                x=(float(m[1]),m[2]); out[x]=d if x not in out else pd.concat([out[x],d]).loc[lambda q:~q.index.duplicated()].sort_index()
    return out
def delta(u):
    """evening -> {(strike, type): candles}"""
    by={}
    for f in glob.glob(f'more/D_*_{u}_*.csv.gz'):
        _,y,_,k,e=os.path.basename(f)[:-7].split('_'); end=int(pd.Timestamp(f'20{e[4:]}-{e[2:4]}-{e[:2]} 12:00').timestamp()); by.setdefault(end,{})[float(k),'CE' if y=='C' else 'PE']=rd2(os.path.basename(f)[:-7])
    return by
def chg(O,t,p,n,ms=(3,5,10,15)):
    kk=sorted({k for k,_ in O},key=lambda k:abs(k-p))[:n]; r={}
    tot=0; c={m:0. for m in ms}; q={m:0. for m in ms}; seen=0
    for k in kk:
        for y,w in (('CE',c),('PE',q)):
            d=O.get((k,y))
            if d is None or not len(d): continue
            i=np.searchsorted(d.index.values,t,side='right')-1
            if i<0 or t-d.index.values[i]>1800: continue
            v=d.oi.values; a=v[i]
            if not a>0: continue
            tot+=a; seen+=1
            for m in ms:
                j=np.searchsorted(d.index.values,t-m*60,side='right')-1
                if j>=0 and v[j]>0: w[m]+=a-v[j]
    if not tot or seen<6: return None
    for m in ms: r[f'c{m}_']=100*c[m]/tot; r[f'p{m}_']=100*q[m]/tot
    return r
FRESH='fresh' in sys.argv
POL={k:exits.POL[k] for k in ('wait for 2 stops','stop follows price','lock: from +0.5, give back 1/3','lock: from +0.5, give back 1/2','lock +1 1/3, no target','out after 30 min')}
exits.SPR.update(mcx=.006,crypto=.008)
def prem(u,g,X,O,T):
    """real premiums"""
    S=T; t=S.index.values.astype('int64'); o,h,l,c=(S[x].values for x in 'ohlc'); pos={x:i for i,x in enumerate(t)}; out=[]
    for r in X.itertuples():
        i=pos.get(r.t); OO=O(r.t) if callable(O) else O
        if i is None or i+5>=len(t) or not OO: continue
        j=i+1; k=min(len(t),j+120); 
        if g!='crypto': k=j+np.searchsorted((t[j:k]+19800)//86400,(r.t+19800)//86400,side='right')
        gap=np.flatnonzero(np.diff(t[j:k])>600); k=j+gap[0]+1 if len(gap) else k
        if k-j<10: continue
        s=r.s; e=o[j]; A=r.A; call=s>0; Q=None
        for K in sorted({a for a,_ in OO},key=lambda a:abs(a-e))[:3]:
            q=OO.get((K,'CE' if call else 'PE')); 
            if q is None: continue
            a,b=np.searchsorted(q.index.values,[t[j]-900,t[k-1]+1]); z=q.iloc[a:b]
            if FRESH and (t[j] not in z.index or t[i] not in z.index or (g!='crypto' and not z.v.get(t[j],0)>0)): continue
            if (z.index.values>=t[j]).sum()<.35*(k-j) or not (z.index.values<=t[j]).any(): continue
            w=z.reindex(t[j:k]); cc=z.c.reindex(np.union1d(z.index.values,t[j:k])).ffill().reindex(t[j:k]).values
            P=tuple(np.where(np.isfinite(w[y].values),w[y].values,np.r_[cc[0],cc[:-1]] if y=='o' else cc) for y in 'ohlc'); Q=(K,P); break
        if Q is None: continue
        K,P=Q; p0=P[0][0]
        if not p0>0: continue
        sp=exits.SPR[g]; left={'crypto':86400.}.get(g,20*86400.); sd={'index':.13,'stock':.24,'mcx':.35,'crypto':.5}[g]
        dl=abs(float(exits.bs(e*1.0005,K,left,sd,call)-exits.bs(e*.9995,K,left,sd,call))/(e*.001)); p1=p0*(1+sp); fee=2*min(.0001*e,.035*p0)*1.18 if g=='crypto' else .006*p0; cost=2*sp*p0+fee; risk=dl*1.5*A+cost
        row=[r.Index]
        for nm,po in POL.items():
            x,why,pk=exits.walk(P,(h[j:k],l[j:k],c[j:k]),s,e,A,p1,risk,cost,po)
            if x is None: n,sx=why; x=exits.x_at(P,(h[j:k],l[j:k],c[j:k]),n,sx,s)
            x=max(.05,x*(1-sp)); row+=[(x-p1-fee)/risk,pk/risk]
        out.append(row)
    return pd.DataFrame(out,columns=['i']+[f'{a}|{b}' for a in POL for b in('r','pk')]).set_index('i')
def show(X,title):
    for c in ('c30','c60'): X[c+'_']=X[c].clip(-4,8)
    a=X.groupby('kind').agg(n=('c30_','size'),c10=('c10',lambda v:v.clip(-4,8).mean()),c30=('c30_','mean'),se30=('c30_','sem'),c60=('c60_','mean'),se60=('c60_','sem'))
    for nm in POL: 
        if nm+'|r' in X: a[nm.replace('lock','L').replace('give back','')[:22]]=X.groupby('kind')[nm+'|r'].mean()
    print('\n##',title); print(a.round(2).to_string())
if __name__=="__main__":
    T0=time.time(); R=[]
    events.chain=lambda *a:None
    S=sorted({re.match(r'O_(.+)_2027',os.path.basename(f))[1] for h in('hist/','more/') for f in glob.glob(h+'O_*_2027-01-25_*')})
    gr=lambda u:'index' if u in('NIFTY','BANKNIFTY','SENSEX','FINNIFTY','MIDCPNIFTY') else 'mcx' if u in('CRUDEOIL','NATURALGAS','GOLDM','SILVERM') else 'stock'
    for u,g in [(u,gr(u)) for u in S]+[('BTC','crypto'),('ETH','crypto')]:
        out=[]
        base.H='hist/'; events.rd=rd2
        events.run(u,g,out); E=pd.DataFrame(out)
        if not len(E): print('none',u); continue
        E=E[E.t>=T('2026-11-09')].reset_index(drop=True)
        if g=='crypto':
            by=delta(u); ends=np.array(sorted(by)); pick=lambda t:(by[ends[i]] if (i:=np.searchsorted(ends,t+5*3600))<len(ends) and ends[i]-t<30*3600 else None)
        else: O=opts2(u); pick=lambda t:O
        f=[]
        for r in E.itertuples():
            OO=pick(r.t); f.append((chg(OO,r.t,r.p,7) if OO else None) or {})
        E=pd.concat([E,pd.DataFrame(f,index=E.index)],axis=1)
        if 'c5_' not in E or E.c5_.notna().sum()<5: print('no oi',u,len(E)); continue
        E=E[E.c5_.notna()]; F=events.frame(u,g)
        P=prem(u,g,E,pick if g=='crypto' else O,F); E=E.join(P); R.append(E); print(u,g,len(E),len(P),round(time.time()-T0),end=' | ',flush=True)
    R=pd.concat(R,ignore_index=True); R['d']=day(R.t).date.astype(str)
    def kind(m):
        c,p=R[f'c{m}_'],R[f'p{m}_']; s=R.s
        return np.select([(c>0)&(p>0),(c<0)&(p<0),(s*c<0)&(s*p>0),(s*c>0)&(s*p<0)],['1 both added','2 both closed','3 text book agrees','4 text book against'],'5 no change')
    G={'FOUND ON: NIFTY, Bank NIFTY':R.u.isin(['NIFTY','BANKNIFTY']),'EXAM: SENSEX, FINNIFTY, MIDCPNIFTY':R.u.isin(['SENSEX','FINNIFTY','MIDCPNIFTY']),'EXAM: stocks':R.g=='stock','EXAM: commodities':R.g=='mcx','EXAM: Bitcoin, Ether':R.g=='crypto'}
    for m in (5,10,15):
        R['kind']=kind(m); print(f'\n\n==== positions over {m} minutes')
        for n,w in G.items(): show(R[w].copy(),n)
    R['kind']=kind(5)
    for n,w in G.items():
        for a,b in (('2026-11-09','2026-12-04'),('2026-12-05','2026-12-28'),('2026-12-29','2027-01-02')): show(R[w&(R.d>=a)&(R.d<=b)].copy(),f'{n} {a} to {b}')
    print('\n\n==== ways out, every event, real premium')
    for n,w in G.items():
        X=R[w]; print('\n##',n,len(X))
        for nm in POL:
            r,pk=X[nm+'|r'].dropna(),X[nm+'|pk'].dropna(); print(f'{nm:34s} n {len(r)} avg {r.mean():+.3f} (±{r.sem():.3f}) won {(r>0).mean():.0%} swing {r.std():.2f} gain 0.5+ lost again {((pk>=.5)&(r<0)).mean():.0%}')
    import gzip,base64
    K=['u','g','t','s','A','p','r3','eff','R30','b60','vw','tr','gz','near','v3','v30','o5','o15','c10','c30','c60','f30','a30']+[c for c in R if re.match(r'^[cp]\d+_$',c)]+[f'{a}|r' for a in POL]; z=base64.b64encode(gzip.compress(R[K].round(3).to_csv(index=False).encode(),9)).decode(); print('B64BEGIN'); [print(z[i:i+8000]) for i in range(0,len(z),8000)]; print('B64END')
