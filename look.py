"""Prices only: is the data flow quick enough for all stocks with options, all strategies and all combinations? Prints no secrets."""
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
E.may_enter=lambda g,n:True; E.is_open=lambda g,n:True; E.close_all=lambda g,n:n+7200
for n in range(8):
    t=time.time(); got=i.poll(t,list(e.markets)); a=time.time(); e.step(time.time(),got); print("poll",round(a-t,2),"step",round(time.time()-a,2),"signals",len(e.following),"own trades",len(e.own),"open",sum(len(x.open) for x in e.accounts.values()),"accounts",len(e.combos.purses),"requests",len(i.live.calls),dict(e.errors),e.last_error); time.sleep(4)
print(collections.Counter(f.rule for f in e.following).most_common(15)); print(e.said); print("mates",collections.Counter(len(f.mates) for f in e.following))
import json,lzma,resource
t=time.time(); b=json.dumps(e.pack(),default=lambda o:o.item()).encode(); z=lzma.compress(b,preset=1); print("state",len(b)//1000,"KB",len(z)//1000,"KB in",round(time.time()-t,1),"s; memory",resource.getrusage(resource.RUSAGE_SELF).ru_maxrss//1000,"MB")
