import sys; sys.argv=['x','fresh']
import events; events.chain=lambda *a:None
from exam import rd2
from base import *
from box import *
import warnings; warnings.filterwarnings('ignore'); events.rd=rd2
def arr(u,g,a='2023-01-01'):
    d=events.frame(u,g); d=d[d.index>=T(a)]; t=d.index.values.astype('int64')+19800; return t,*(d[x].values.astype(float) for x in 'ohlc'),t//86400,(t%86400)//60
def show(D):
    for n,x in D.groupby('n'):
        y=x.day; q=(x.r-x.r.mean()).groupby(x.day).sum(); se=(q**2).sum()**.5/len(x); print(f'{n:34s} n {len(x):5d} avg {x.r.mean():+.3f} ±{se:.3f} won {(x.r>0).mean():.0%} {x.why.value_counts(normalize=True).round(2).to_dict()} up {x.r[x.s>0].mean():+.2f} down {x.r[x.s<0].mean():+.2f} | halves {x.r[y<=y.median()].mean():+.3f} {x.r[y>y.median()].mean():+.3f}')
B=dict(need_gap=False); N=dict(need_gap=False,need_leg=False)
K={'break, zone':(B,dict(entry='break',target='zone')),'break, 2R':(B,dict(entry='break',target='2')),'return to gap, zone':({},dict(entry='top',target='zone')),'return to gap, 2R':({},dict(entry='top',target='2')),'return to gap, zone, 2 days':({},dict(entry='top',target='zone',hold=2)),'break, 2R (no fall needed)':(N,dict(entry='break',target='2')),'break, zone (no fall needed)':(N,dict(entry='break',target='zone'))}
S=sorted({os.path.basename(f)[2:-7] for f in glob.glob('hist/S_*.csv.gz')}-{'NIFTY','BANKNIFTY','SENSEX','FINNIFTY','MIDCPNIFTY'})
for name,us,g,cost in (('NIFTY 2023-2026',['NIFTY'],'index',.0002),('Bank NIFTY 2023-2026',['BANKNIFTY'],'index',.0003),('40 stocks Nov-Dec 2026',S,'stock',.0006),('commodities',['CRUDEOIL','NATURALGAS','GOLDM','SILVERM'],'mcx',.0006),('Bitcoin, Ether',['BTC','ETH'],'crypto',.0008)):
    out=[]
    for u in us:
        t,o,h,l,c,day,m=arr(u,g,'2023-01-01' if g=='index' else '2026-11-15' if g=='mcx' else '2026-10-25'); F={}
        for n,(fk,tk) in K.items():
            key=str(fk)
            if key not in F: F[key]=find(t,o,h,l,c,day,cont=g=='crypto',open_s={'index':555,'stock':555,'mcx':540,'crypto':0}[g]*60,**fk)
            k,A,X=F[key]
            for r in X.itertuples():
                q=trade(t,o,h,l,c,day,k,A,r,close_m=None if g=='crypto' else {'index':920,'stock':915,'mcx':1400}[g],mins=m,cost=c[min(int(r.brk),len(c)-1)]*cost,**tk)
                if q: out.append((u,n,int(r.day),r.s,*q[:4]))
    print('\n##',name); show(pd.DataFrame(out,columns=['u','n','day','s','r','why','risk','rr']))
# the owner's own trade
t,o,h,l,c,day,m=arr('NIFTY','index','2026-12-01'); k,A,X=find(t,o,h,l,c,day,open_s=555*60,L=2.); f=lambda i: pd.to_datetime(t[int(i)],unit='s').strftime('%d %b %H:%M')
print('\nfound in the last week'); 
for r in X.itertuples():
    if t[int(r.known)]>=T('2026-12-28')+19800: print('up' if r.s>0 else 'down','breakout candle ends',f(r.brk),f'box {r.bl:.0f}-{r.bh:.0f} ({r.m} candles) fall before {r.leg:.1f} gap {r.bot:.0f}-{r.top:.0f} usual candle {r.a:.0f}',trade(t,o,h,l,c,day,k,A,r,entry='top',target='zone',hold=2),trade(t,o,h,l,c,day,k,A,r,entry='mid',target='zone',hold=2))
a=np.searchsorted(t,T('2026-12-31 12:30')+19800); kk=[i for i in range(len(k['c'])) if T('2026-12-31 12:00')+19800<=t[k['i0'][i]]<=T('2026-12-31 15:00')+19800]
for i in kk: print(f(k['i0'][i]),*(round(k[x][i],1) for x in 'ohlc'))
w=(t>=T('2026-12-31 13:15')+19800); print('lowest after 1:15 PM on 31 Dec',l[w&(day==day[a])].min(),'next day low',l[w&(day>day[a])].min(),'reached 25274 first at',f(np.flatnonzero(w&(h>=25274))[0]))
