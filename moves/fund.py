import os, json, time, gzip, collections, urllib.request as u, urllib.parse as q
T=os.environ.get('UPSTOX_ACCESS_TOKEN') or ''; print('@@ fund', flush=True)
def g(p,base='https://api.upstox.com/v2/'):
    for n in range(4):
        try:
            time.sleep(0.15)
            with u.urlopen(u.Request(base+p,headers={'Accept':'application/json','User-Agent':'league',**({'Authorization':'Bearer '+T} if base.endswith('v2/') else {})}),timeout=30) as f: b=f.read(); return json.loads(gzip.decompress(b) if b[:2]==b'\x1f\x8b' else b)
        except Exception as x: e=type(x).__name__+' '+str(x)[:60]; time.sleep(2)
    return dict(err=e)
R=g('NSE.json.gz','https://assets.upstox.com/market-quote/instruments/exchange/')
fut={r['underlying_key'] for r in R if r.get('segment')=='NSE_FO' and r.get('instrument_type')=='FUT' and r.get('underlying_type')=='EQUITY'}
E=[r for r in R if r.get('segment')=='NSE_EQ' and r['instrument_key'] in fut]; print(len(fut),len(E),{k:E[0].get(k) for k in ('instrument_key','trading_symbol','name','short_name','isin','instrument_type')})
C=collections.Counter(); ends=collections.Counter(); odd=[]; rows=[]
for r in E:
    got=None
    for k in ('consolidated','standalone'):
        d=g(f"fundamentals/{r['isin']}/income-statement?type={k}&time_period=quarterly")
        x={y['category']:y.get('history') or [] for y in ((d.get('data') or {}).get('income_statement') or [])}
        C[k, tuple(sorted((a,len(b)) for a,b in x.items())), d.get('err','')]+=1
        if x.get('net_profit'): got=x; break
    if got: ends[got['net_profit'][0]['period']]+=1; rows.append((r['trading_symbol'],[h['value'] for h in got['net_profit']]))
    else: odd.append(r['trading_symbol'])
    s=g(f"fundamentals/{r['isin']}/share-holdings"); C['hold',tuple(sorted(y['category'] for y in s.get('data') or [])),s.get('err','')]+=1
for k,v in C.most_common(25): print(v,k)
print(ends, 'without results',odd); print(rows[:12])
Y=g('fundamentals/INE002A01018/income-statement?type=consolidated&time_period=yearly'); print(json.dumps(Y)[:600])
n=collections.Counter(); t0=time.time(); ex=None; M=None
for i in range(0,len(E),30):
    ks=[r['instrument_key'] for r in E[i:i+30]]; d=g('news?category=instrument_keys&instrument_keys='+q.quote(','.join(ks),safe='')+'&page_number=1&page_size=100'); M=d.get('metadata') or d.get('meta_data') or d
    for k,v in (d.get('data') or {}).items(): n[k]+=len(v); ex=ex or {a:str(b)[:80] for a,b in v[0].items()}
    print(i,json.dumps(M)[:160],sum(len(v) for v in (d.get('data') or {}).values()))
print(len(n),'with news',sum(n.values()),sorted(n.values())[-10:],ex)
