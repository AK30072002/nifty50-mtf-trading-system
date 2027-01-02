import urllib.request as u, json, time
def g(url,h={},n=300):
    try:
        r=u.Request(url,headers={'User-Agent':'stock-portfolio research (ajaikrishna15718@gmail.com)',**h})
        with u.urlopen(r,timeout=25) as f: b=f.read(); return f.status,len(b),b[:n].decode('utf8','replace').replace('\n',' | ')
    except Exception as x: return type(x).__name__,str(x)[:100]
print('@@ web',flush=True)
B={'User-Agent':'Mozilla/5.0'}
for x in ('https://stooq.com/robots.txt','https://query1.finance.yahoo.com/robots.txt','https://api.nasdaq.com/robots.txt','https://news.google.com/robots.txt','https://data.sec.gov/robots.txt','https://api.gdeltproject.org/robots.txt','https://www.bseindia.com/robots.txt','https://www.screener.in/robots.txt'): print(x,g(x,n=900)); 
print(g('https://stooq.com/q/d/l/?s=aapl.us&i=d&d1=20261201&d2=20270101',n=500))
print(g('https://query1.finance.yahoo.com/v8/finance/chart/AAPL?range=5d&interval=1d',B,500))
print(g('https://api.nasdaq.com/api/quote/AAPL/historical?assetclass=stocks&fromdate=2026-12-20&limit=10&todate=2027-01-02',{**B,'Accept':'application/json'},600))
print(g('https://data.sec.gov/api/xbrl/companyconcept/CIK0000320193/us-gaap/NetIncomeLoss.json',n=600))
print(g('https://data.sec.gov/submissions/CIK0000320193.json',n=300))
print(g('https://api.gdeltproject.org/api/v2/doc/doc?query=%22Reliance%20Industries%22%20sourcelang:english&mode=artlist&format=json&maxrecords=5&timespan=3d',n=700))
print(g('https://news.google.com/rss/search?q=%22Apple%22+stock+when:2d&hl=en-US&gl=US&ceid=US:en',n=300))
print(g('https://www.federalreserve.gov/robots.txt'))
