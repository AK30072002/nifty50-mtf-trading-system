import sys; sys.argv=['x','fresh']
import events; events.chain=lambda *a:None
from exam import rd2,opts2,delta
from base import *
import warnings; warnings.filterwarnings('ignore'); events.rd=rd2
out=[]
def at(d,t,tol=300):
    ix=d.index.values; i=np.searchsorted(ix,t,side='right')-1; return None if i<0 or t-ix[i]>tol else d.iloc[i]
S=sorted({re.match(r'O_(.+)_2027',os.path.basename(f))[1] for h in('hist/','more/') for f in glob.glob(h+'O_*_2027-01-25_*')})
gr=lambda u:'index' if u in('NIFTY','BANKNIFTY','SENSEX','FINNIFTY','MIDCPNIFTY') else 'mcx' if u in('CRUDEOIL','NATURALGAS','GOLDM','SILVERM') else 'stock'
for u,g in [(u,gr(u)) for u in S]+[('BTC','crypto'),('ETH','crypto')]:
    d=events.frame(u,g); d=d[d.index>=T('2026-11-09')]; t=d.index.values.astype('int64'); c=d.c.values; h,l=d.h.values,d.l.values; D=(t+19800)//86400; mi=((t+19800)%86400)//60
    a=pd.Series(h-l).ewm(alpha=1/70).mean().values*2.2      # roughly a usual 5-minute candle
    if g=='crypto': by=delta(u); ends=np.array(sorted(by))
    else: O=opts2(u)
    w0,w1={'index':(590,870),'stock':(590,870),'mcx':(590,1300),'crypto':(0,1440)}[g]
    for i in np.flatnonzero((mi%15==0)&(mi>=w0)&(mi<=w1)):
        if i<30 or i+61>=len(t) or D[i+60]!=D[i] and g!='crypto' or t[i]-t[i-15]>1200: continue
        if g=='crypto':
            q=np.searchsorted(ends,t[i]+5*3600); 
            if q>=len(ends) or ends[q]-t[i]>30*3600: continue
            O=by[ends[q]]
        ks=sorted({k for k,_ in O},key=lambda k:abs(k-c[i])); K=ks[0]; ok=True; r={}
        for y in('CE','PE'):
            z=O.get((K,y)); x0=at(z,t[i]) if z is not None else None; x1=at(z,t[i]-900) if z is not None else None
            if x0 is None or x1 is None or not x0.oi>0 or not x1.oi>0: ok=False; break
            r[y]=(x0.c-x1.c,x0.oi/x1.oi-1)
        if not ok: continue
        ce=pe=ce0=pe0=0.
        for k in ks[:9]:
            for y in('CE','PE'):
                z=O.get((k,y)); x=at(z,t[i],7200) if z is not None else None
                if x is not None and x.oi>0:
                    if y=='CE': ce+=x.oi
                    else: pe+=x.oi
        A=a[i]; 
        if not A>0 or not ce>0: continue
        out.append((u,g,t[i],D[i],(c[i]-c[i-15])/A,*r['CE'],*r['PE'],pe/ce,np.clip((c[i+30]-c[i])/A,-5,5),np.clip((c[i+60]-c[i])/A,-5,5)))
X=pd.DataFrame(out,columns=['u','g','t','D','m15','cp','co','pp','po','pcr','f30','f60']); X['G']=np.where(X.u.isin(['NIFTY','BANKNIFTY']),'NIFTY+BN',np.where(X.g=='index','other idx',X.g))
def cl(x,y):
    if len(x)<15: return f'n{len(x)}'
    m=x[y].mean(); q=(x[y]-m).groupby(x.D).sum(); return f'{m:+.3f}±{(q**2).sum()**.5/len(x):.3f} n{len(x)}'
kl=lambda p,o: np.select([(p>0)&(o>0),(p<0)&(o>0),(p<0)&(o<0),(p>0)&(o<0)],['long buildup','short buildup','long unwinding','short covering'],'none')
X['C']=kl(X.cp,X.co); X['P']=kl(X.pp,X.po); tb={'long buildup':1,'short buildup':-1,'long unwinding':-1,'short covering':1,'none':0}
X['sC']=X.C.map(tb); X['sP']=-X.P.map(tb)
print('\n### premium and OI at the strike next to price, last 15 minutes; move of the next 30 and 60 minutes in the direction the text book says, in usual 5-minute candles')
for G,x in X.groupby('G'):
    print('\n##',G,len(x))
    for (a,b),z in x[(x.sC==x.sP)&(x.sC!=0)].groupby(['C','P']):
        z=z.copy(); z['a']=z.sC*z.f30; z['b']=z.sC*z.f60; print(f'call {a:15s} put {b:15s} 30 min {cl(z,"a")} 60 min {cl(z,"b")}')
    z=x[(x.sC==x.sP)&(x.sC!=0)].copy(); z['a']=z.sC*z.f30; z['b']=z.sC*z.f60; print(f'{"both say the same":36s} 30 min {cl(z,"a")} 60 min {cl(z,"b")}'); z=x.copy(); z['a']=np.sign(z.m15)*z.f30; z['b']=np.sign(z.m15)*z.f60; print(f'{"only the direction of the price":36s} 30 min {cl(z,"a")} 60 min {cl(z,"b")}')
print('\n### PCR (open puts / open calls around the price), next 60 minutes, up is plus')
for G,x in X.groupby('G'):
    x=x.copy(); x['rk']=x.groupby('u').pcr.transform(lambda s:s.rank(pct=True)); print('##',G,'PCR above 1:',cl(x[x.pcr>1],'f60'),'| below 1:',cl(x[x.pcr<1],'f60'),'| highest fifth of its own:',cl(x[x.rk>.8],'f60'),'| lowest fifth:',cl(x[x.rk<.2],'f60'),'| all',cl(x,'f60'))
