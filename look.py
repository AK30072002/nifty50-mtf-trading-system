"""Prices only: does the shared data flow work with the read-only token? Prints no secrets."""
import time
from league.data import India, token
i=India(token()); t=time.time(); ms=i.load(t); print(len(ms),"markets",round(time.time()-t,1),"s")
import collections; print(collections.Counter(x["group"] for x in ms.values())); print({k:ms[k]["name"] for k in list(ms)[:12]})
t=time.time(); got=i.poll(t,list(ms)); print("poll",len(got),round(time.time()-t,2),"s"); print({k:(v["bars"][0].c,v["bars"][0].oi,round(v["book"],2)) for k,v in got.items() if k in("NIFTY","SENSEX","BANKNIFTY","RELIANCE","CRUDEOIL","NATURALGAS","GOLDM","SILVERM")}); print("missing",[k for k in ms if k not in got][:20])
for k in ("CRUDEOIL","NATURALGAS","GOLDM","SILVERM"):
    p=got[k]["bars"][0].c
    for side in (1,-1):
        cs=i.contracts(k,side,p,120,time.time()); q=i.quotes(cs)
        for c in cs:
            x=q.get(c.key); print(k,p,c.symbol,"worth",c.worth,x and (x.bids[:3],x.asks[:3],x.last,x.oi))
h=i.history("CRUDEOIL",time.time()); print("history",len(h),h[-1]); 
for k in ("NIFTY","RELIANCE","SENSEX"):
    p=got[k]["bars"][0].c; cs=i.contracts(k,1,p,120,time.time()+15*3600); q=i.quotes(cs); print(k,p,[(c.symbol,c.worth,(q[c.key].bids[:1],q[c.key].asks[:1],q[c.key].last)) for c in cs if c.key in q])
raw=i._quotes([ms["CRUDEOIL"]["chart"]]); print(raw)
