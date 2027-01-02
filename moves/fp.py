"""The footprint idea of the reels on Bitcoin and Ether, where the volume of buyers and sellers is public: a level breaks, and the orders agree (real break) or not (trap). Binance spot, one-minute candles."""
import io, zipfile, urllib.request, numpy as np, pandas as pd, warnings; warnings.filterwarnings('ignore')
from concurrent.futures import ThreadPoolExecutor
def get(u,y,m):
    url=f'https://data.binance.vision/data/spot/monthly/klines/{u}/1m/{u}-1m-{y}-{m:02d}.zip'
    try: z=zipfile.ZipFile(io.BytesIO(urllib.request.urlopen(url,timeout=60).read()))
    except Exception as e: return None
    d=pd.read_csv(z.open(z.namelist()[0]),header=None,usecols=[0,1,2,3,4,5,9]); d.columns=list('tohlcvb'); d=d[pd.to_numeric(d.t,errors='coerce').notna()].astype(float); d['t']=np.where(d.t>1e14,d.t/1e6,d.t/1e3).astype('int64'); return d
def load(u):
    with ThreadPoolExecutor(8) as p: r=list(p.map(lambda x:get(u,*x),[(y,m) for y in(2022,2023,2024,2025,2026) for m in range(1,13)]))
    return pd.concat([x for x in r if x is not None]).drop_duplicates('t').sort_values('t').reset_index(drop=True)
def se(x,d): q=(x-x.mean()).groupby(d).sum(); return (q**2).sum()**.5/len(x)
def show(n,X,k='f60'):
    if len(X)<30: print(f'{n:58s} n {len(X)}'); return
    print(f'{n:58s} n {len(X):6d} | '+' '.join(f'{q[1:]}min {X[q].mean():+.3f} ±{se(X[q],X.day):.3f}' for q in('f30','f60','f120','f240'))+' | by year '+' '.join(f'{y}:{g.f60.mean():+.2f}' for y,g in X.groupby('y')))
if __name__=='__main__':
    from na import states, play, tell
    for u,rn in (('BTCUSDT',500.),('ETHUSDT',25.)):
        d=load(u); print('\n##',u,len(d),pd.to_datetime(d.t.iloc[0],unit='s'),pd.to_datetime(d.t.iloc[-1],unit='s'))
        g=d.groupby(d.t//300); c=pd.DataFrame(dict(t=g.t.first(),o=g.o.first(),h=g.h.max(),l=g.l.min(),c=g.c.last(),v=g.v.sum(),b=g.b.sum())).reset_index(drop=True)
        pc=c.c.shift(1); A=pd.Series(np.maximum(c.h,pc)-np.minimum(c.l,pc)).ewm(alpha=1/14,adjust=False).mean().shift(1); dl=(2*c.b-c.v)/c.v; rv=c.v/c.v.rolling(288).mean().shift(1)
        z=(dl-dl.rolling(288).mean().shift(1))/dl.rolling(288).std().shift(1)
        hi=c.h.rolling(36).max().shift(1); lo=c.l.rolling(36).min().shift(1); rh=(np.floor(c.h/rn)*rn); rl=(np.ceil(c.l/rn)*rn)
        R=[]
        for s in(1,-1):
            for nm,lev in (('3h',hi if s>0 else lo),('round',rh.where((pc<rh)&(c.h>=rh)) if s>0 else rl.where((pc>rl)&(c.l<=rl)))):
                took=(c.h>lev) if s>0 else (c.l<lev); body=s*(c.c-c.o)/A; x=pd.DataFrame(dict(i=c.index,s=s,k=nm,t=c.t,out=s*(c.c-lev)/A,body=body,z=s*z,dl=s*dl,rv=rv)); x=x[took&lev.notna()]; R.append(x)
        X=pd.concat(R); X=X.sort_values('i'); C=c.c.values; a=A.values
        for m in(6,12,24,48): j=np.minimum(X.i.values+m,len(C)-1); X[f'f{m*5}']=X.s*(C[j]-C[X.i.values])/a[X.i.values]
        X=X[(X.i>400)&(X.i<len(C)-60)]; x=pd.to_datetime(X.t,unit='s'); X['y']=x.dt.year; X['day']=X.t//86400
        print('average move afterwards in usual 5-minute candles, in the direction of the break. Costs of an option there and back: about 0.5 to 1')
        for k in('3h','round'):
            Y=X[X.k==k]; up=Y[Y.out>.1]; show(f'{k}: closes beyond the level',up); show('   orders agree strongly (delta above 1 sigma)',up[up.z>1]); show('   orders agree strongly and high volume',up[(up.z>1)&(up.rv>2)]); show('   orders against it (delta below -0.5 sigma): trap?',up[up.z<-.5]); show('   strong candle but sellers in the majority: trap?',up[(up.body>.7)&(up.dl<0)])
            bk=Y[Y.out<-.05]; show(f'{k}: touched and closed back (false break)',bk); show('   and orders turned against it',bk[bk.z<-1]); show('   and high volume',bk[(bk.z<-1)&(bk.rv>2)])
        # the intraday momentum rule on the same long data
        x=pd.to_datetime(d.t,unit='s'); q=pd.DataFrame(dict(d=x.dt.year*10000+x.dt.month*100+x.dt.day,m=x.dt.hour*60+x.dt.minute,o=d.o,h=d.h,l=d.l,c=d.c,v=d.v)); s=states(q)
        for st in(True,False): tell(f'noise area {u} stop={st}',play(s,0,1425,.0005,stop=st))
