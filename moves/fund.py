import os, json, urllib.request as u
T=os.environ.get('UPSTOX_ACCESS_TOKEN') or ''; print('@@ fund', 'token there' if T else 'no token', flush=True)
def g(p):
    try:
        with u.urlopen(u.Request('https://api.upstox.com/v2/'+p,headers={'Accept':'application/json','User-Agent':'league','Authorization':'Bearer '+T}),timeout=20) as f: return json.load(f)
    except Exception as x: return dict(err=type(x).__name__+' '+str(x)[:80])
for i in ('INE002A01018',):
    for q in ('income-statement?time_period=quarterly&type=consolidated','income-statement?time_period=quarterly&type=standalone','share-holdings','key-ratios','corporate-actions'):
        d=g(f'fundamentals/{i}/{q}'); print(q, json.dumps(d)[:1500])
d=g('news?category=instrument_keys&instrument_keys=NSE_EQ%7CINE002A01018,NSE_EQ%7CINE040A01034&page_size=100'); x=d.get('data') or {}; print(list(x)[:3],[len(v) for v in x.values()] if isinstance(x,dict) else len(x),d.get('metadata') or d.get('meta_data') or d.get('err')); 
