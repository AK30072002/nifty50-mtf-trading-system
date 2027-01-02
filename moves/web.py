import urllib.request as u, json, time, gzip
def g(url,h={},n=300,full=False):
    try:
        r=u.Request(url,headers={'User-Agent':'stock-portfolio research (ajaikrishna15718@gmail.com)',**h})
        with u.urlopen(r,timeout=25) as f:
            b=f.read(); b=gzip.decompress(b) if b[:2]==b'\x1f\x8b' else b
            return b if full else (f.status,len(b),b[:n].decode('utf8','replace').replace('\n',' | '))
    except Exception as x: return b'{}' if full else (type(x).__name__,str(x)[:100])
print('@@ web',flush=True)
for x in ('https://api.kraken.com/robots.txt','https://www.nasdaq.com/robots.txt','https://seekingalpha.com/robots.txt','https://www.globenewswire.com/robots.txt','https://feeds.finance.yahoo.com/robots.txt','https://www.sec.gov/robots.txt'): print(x,g(x,n=500))
p=json.loads(g('https://api.kraken.com/0/public/AssetPairs?aclass_base=tokenized_asset',full=True)); r=p.get('result') or {}; print(p.get('error'),len(r),list(r)[:400])
for k in ('AAPLxUSD','NVDAxUSD','TSLAxUSD'):
    d=json.loads(g(f'https://api.kraken.com/0/public/OHLC?pair={k}&interval=1440&asset_class=tokenized_asset',full=True)); print(k,d.get('error'),[ (len(v),v[0],v[-8:]) for v in (d.get('result') or {}).values() if isinstance(v,list)])
print(g('https://www.nasdaq.com/feed/rssoutbound?symbol=AAPL',n=1200))
print(g('https://seekingalpha.com/api/sa/combined/AAPL.xml',n=800))
print(g('https://www.globenewswire.com/RssFeed/country/United%20States/feedTitle/x',n=500))
print(g('https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&output=atom',n=500))
x=json.loads(g('https://assets.upstox.com/market-quote/instruments/exchange/US.json.gz',full=True) or b'[]'); print(len(x),x[:1])
print(g('https://api.upstox.com/v3/historical-candle/US_EQ%7CAAPL/days/1/2026-12-31/2026-12-01',n=400))
time.sleep(6); print(g('https://api.gdeltproject.org/api/v2/doc/doc?query=%22Apple%20Inc%22%20sourcelang:english&mode=artlist&format=json&maxrecords=5&timespan=3d',n=700))
print(g('https://huggingface.co/Xenova/finbert/resolve/main/config.json',n=600)); print(g('https://huggingface.co/api/models/Xenova/finbert',n=900)); print(g('https://huggingface.co/api/models/ProsusAI/finbert',n=300))
print(g('https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500',n=200))
