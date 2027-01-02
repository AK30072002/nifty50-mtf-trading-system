import warnings; warnings.filterwarnings('ignore')
import events; events.chain=lambda *a:None
from exam import rd2; events.rd=rd2
import pandas as pd,numpy as np; from gen import prep; from night import *
import json,urllib.request
for u in('NIFTY','BANKNIFTY'):
    d=events.frame(u,'index'); x=pd.to_datetime(d.index.values.astype('int64')+19800,unit='s'); m=x.hour*60+x.minute; a=pd.DataFrame(dict(d=x.year*10000+x.month*100+x.day,m=m,o=d.o.values,h=d.h.values,l=d.l.values,c=d.c.values,v=np.nan_to_num(d.fv.values))); a=a[(a.m>=555)&(a.m<930)].drop_duplicates(['d','m']).sort_values(['d','m']); b,D,T=prep(a.assign(k=(a.m-555)//5).groupby(['d','k']).agg(o=('o','first'),h=('h','max'),l=('l','min'),c=('c','last'),v=('v','sum')).reset_index(),48,12); show('RESULT '+u+' 2023 on',nights(b,D))
# which hourly candles does the broker give, and how far back do day candles go
def get(u): return json.loads(urllib.request.urlopen(urllib.request.Request('https://api.upstox.com/v3/historical-candle/'+u,headers={'Accept':'application/json','User-Agent':'Mozilla/5.0'}),timeout=30).read())['data']['candles']
import sys; sys.path.insert(0,'lg'); from league.data import India; import time; from urllib.parse import quote
i=India('none'); i.load(time.time())
for k in('NIFTY','RELIANCE','CRUDEOIL','GOLDM','SENSEX'):
    c=quote(i.markets[k]['chart'],safe='')
    for w in('days/1/2027-01-01/2023-12-20','hours/1/2027-01-01/2026-10-05','hours/4/2027-01-01/2026-10-05'):
        try: r=get(f'{c}/{w}'); print('RESULT',k,w,len(r),'first',r[-1][:5],'then',[x[0][11:16] for x in r[-9:]][::-1])
        except Exception as e: print('RESULT',k,w,type(e).__name__,getattr(e,'read',lambda:b'')()[:200])
try: r=get('NSE_INDEX%7CIndia%20VIX/days/1/2027-01-01/2026-11-20'); print('RESULT VIX',len(r),r[0][:5])
except Exception as e: print('RESULT VIX',e)
