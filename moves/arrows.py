from base import *
S=rd('S_NIFTY'); F=rd('F_NIFTY_0_2027-01-25'); W=opts('NIFTY','2027-01-05')
A=[('12-29 15:00','12-29 15:29',1),('12-30 09:15','12-30 09:35',1),('12-30 10:00','12-30 11:25',-1),('12-30 11:45','12-30 12:45',-1),('12-30 12:50','12-30 13:35',-1),('12-30 14:20','12-30 15:10',-1),('12-30 15:05','12-30 15:29',1),('12-31 10:05','12-31 10:40',-1),('12-31 12:35','12-31 13:15',1),('12-31 13:10','12-31 13:45',-1),('12-31 14:00','12-31 14:30',1),('12-31 15:00','12-31 15:29',1),('01-01 09:40','01-01 10:10',1),('01-01 13:25','01-01 14:00',-1)]
f=lambda t: day([t])[0].strftime('%d %b %H:%M')
for i,(a,b,s) in enumerate(A,1):
    y='2027-' if a[:2]=='01' else '2026-'
    w=S.loc[T(y+a):T(y+b)]
    best=(0,None,None); ext=None
    for t,r in w.iterrows():
        p=r.l if s>0 else r.h
        if ext is None or s*(p-ext[1])<0: ext=(t,p)
        q=s*((r.h if s>0 else r.l)-ext[1])
        if q>best[0]: best=(q,ext[0],t)
    q,t0,t1=best; p0=S.loc[t0].l if s>0 else S.loc[t0].h
    k=round(S.loc[t0].c/50)*50; typ='CE' if s>0 else 'PE'; O=W[k,typ]
    pre=S.loc[t0-3600*3:t0]; atr=(pre.h-pre.l).tail(60).mean()
    d=lambda D,col,n,t: (D[col].asof(t)-D[col].asof(t-n*60))
    o0=O.c.asof(t0+60); seg=O.loc[t0+60:T(y+a[:5]+' 15:20')]; pk=seg.h.max(); tpk=seg.h.idxmax() if len(seg) else t0; aft=seg.loc[tpk:].l.min()
    near=lambda ty,n,t: sum(d(W[x,ty],'oi',n,t) for x in range(int(k)-150,int(k)+200,50) if (x,ty) in W)
    base=lambda ty,t: sum(W[x,ty].oi.asof(t) for x in range(int(k)-150,int(k)+200,50) if (x,ty) in W)
    vol=F.v.loc[t0:t0+300].mean()/F.v.loc[t0-3600:t0].mean(); m=max(1,int((t1-t0)//60))
    print(f"{i:2d} {f(t0)} to {f(t1)[7:]} {'UP  ' if s>0 else 'DOWN'} {q:4.0f} pts {m:3d} min|1m usual {atr:4.1f}|first 3m {s*(S.c.asof(t0+120)-p0):4.0f} 5m {s*(S.c.asof(t0+240)-p0):4.0f}|vol x{vol:.1f}|futOI 15m before {d(F,'oi',15,t0)/F.oi.asof(t0):+.2%} during {(F.oi.asof(t1)-F.oi.asof(t0))/F.oi.asof(t0):+.2%}|calls before {near('CE',15,t0)/base('CE',t0):+.1%} during {near('CE',m,t1)/base('CE',t0):+.1%}|puts before {near('PE',15,t0)/base('PE',t0):+.1%} during {near('PE',m,t1)/base('PE',t0):+.1%}|{k}{typ} {o0:.0f} peak {pk:.0f} {f(tpk)[7:]} later low {aft:.0f}")
# how often does OI change at all? (granularity)
o=W[25200,'CE'].loc[T('2026-12-31 09:15'):T('2026-12-31 15:30')]; x=o.oi.diff().fillna(0); print('option OI changes in',(x!=0).sum(),'of',len(o),'minutes; every', np.diff(o.index[x!=0]).mean()/60 if (x!=0).sum()>2 else '', 'min')
o=F.loc[T('2026-12-31 09:15'):T('2026-12-31 15:30')]; x=o.oi.diff().fillna(0); print('future OI changes in',(x!=0).sum(),'of',len(o),'minutes'); print(o.head(12)); print(W[25200,'CE'].loc[T('2026-12-31 12:40'):T('2026-12-31 13:10')])
