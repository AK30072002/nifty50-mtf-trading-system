import sys; sys.argv=['x','fresh']; import events; events.chain=lambda *a:None
from exam import rd2; events.rd=rd2; from base import *; from box import *
import warnings; warnings.filterwarnings('ignore')
d=events.frame('NIFTY','index'); d=d[d.index>=T('2023-01-01')]; t=d.index.values.astype('int64')+19800; o,h,l,c=(d[x].values.astype(float) for x in 'ohlc'); day=t//86400; m=(t%86400)//60
f=lambda i: pd.to_datetime(t[int(i)],unit='s').strftime('%d %b %H:%M')
def show(n,x):
    x=pd.DataFrame(x,columns=['day','s','r','why','risk','rr']); q=(x.r-x.r.mean()).groupby(x.day).sum(); print(f'{n:40s} n {len(x):4d} avg {x.r.mean():+.3f} ±{(q**2).sum()**.5/len(x):.3f} won {(x.r>0).mean():.0%}')
for L in (4.,3.,2.,1.):
    k,A,X=find(t,o,h,l,c,day,open_s=555*60,L=L); w=[r for r in X.itertuples() if t[int(r.known)]>=T('2026-12-28')+19800]
    print('fall at least',L,'usual candles:',len(X)); 
    for r in w: print('  ','up' if r.s>0 else 'down',f(r.brk),f'box {r.bl:.0f}-{r.bh:.0f} ({r.m}) fall {r.leg:.1f} gap {r.bot:.0f}-{r.top:.0f} usual {r.a:.0f}',trade(t,o,h,l,c,day,k,A,r,entry='top',target='2',close_m=920,mins=m))
    show('  return, 2 stops',[(int(r.day),r.s,*q[:4]) for r in X.itertuples() if (q:=trade(t,o,h,l,c,day,k,A,r,entry='top',target='2',close_m=920,mins=m,cost=c[int(r.brk)]*.0002))])
    show('  return, zone',[(int(r.day),r.s,*q[:4]) for r in X.itertuples() if (q:=trade(t,o,h,l,c,day,k,A,r,entry='top',target='zone',close_m=920,mins=m,cost=c[int(r.brk)]*.0002))])
i=[i for i in range(len(k['c'])) if T('2026-12-29 09:00')+19800<=t[k['i0'][i]]<=T('2026-12-31 15:30')+19800]
for j in i: print(f(k['i0'][j]),*(round(k[x][j],1) for x in 'ohlc'),round(A[j],1))
