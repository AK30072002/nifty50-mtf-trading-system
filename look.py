"""Prices only: is the data flow quick enough for all stocks with options? Prints no secrets."""
import time, collections
from concurrent.futures import ThreadPoolExecutor
import league.engine as E
from league.data import India, token
i=India(token()); t=time.time(); ms=i.load(t); print(len(ms),"markets",round(time.time()-t,1),"s")
t=time.time(); e=E.Engine(time.time); bad=[]
def one(k):
    try: return k,i.history(k,time.time())
    except Exception as x: return k,x
with ThreadPoolExecutor(8) as p:
    for k,h in p.map(one,ms):
        if isinstance(h,Exception) or not h: bad.append((k,str(h)[:60]))
        else: e.add(i,k,ms[k]["group"],ms[k]["name"],h)
print("history",len(e.markets),"in",round(time.time()-t),"s; bad",bad[:10])
E.may_enter=lambda g,n:True
for n in range(4):
    t=time.time(); got=i.poll(t,list(e.markets)); a=time.time(); e.step(time.time(),got); print("poll",round(a-t,2),"step",round(time.time()-a,2),"signals",len(e.following),"open",sum(len(x.open) for x in e.accounts.values()),"requests",len(i.live.calls),dict(e.errors),e.last_error); time.sleep(3)
print(collections.Counter(f.rule for f in e.following)); print(e.said)
for a in e.accounts.values():
    for p in a.open[:1]: print(a.who,p.contract.symbol,p.lots,p.pay,round(p.paid),round(p.risk),p.why[:80])
