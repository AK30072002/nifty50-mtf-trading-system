"""The setup on prices it has not seen: 2023 to today, and on Bitcoin, Ether and commodities."""
import warnings; warnings.filterwarnings('ignore')
import events; events.chain=lambda *a:None
from exam import rd2; events.rd=rd2
import numpy as np,pandas as pd,json,time,collections,urllib.request,urllib.error,sys,glob,os
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
sys.path.insert(0,'lg'); from gen import *
UA={'Accept':'application/json','User-Agent':'Mozilla/5.0'}
def raw(u):
    for i in range(8):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40).read())
        except urllib.error.HTTPError as e:
            if e.code==429: time.sleep(20*(i+1)); continue
            if e.code in(400,404): return {}
            time.sleep(3)
        except Exception: time.sleep(3)
    return {}
get=lambda u:(raw(u).get('data') or {}).get('candles') or []
C=['fix3','fix6','fixfar','st1_6','st1.5_6','st2_6','ofix3','ofix6','ost0.5_6','ost1_6','ost1.5_6']
def index5(u):
    d=events.frame(u,'index'); x=pd.to_datetime(d.index.values.astype('int64')+19800,unit='s'); m=x.hour*60+x.minute; a=pd.DataFrame(dict(d=x.year*10000+x.month*100+x.day,m=m,o=d.o.values,h=d.h.values,l=d.l.values,c=d.c.values,v=np.nan_to_num(d.fv.values))); a=a[(a.m>=555)&(a.m<930)].drop_duplicates(['d','m']).sort_values(['d','m']); return a.assign(k=(a.m-555)//5).groupby(['d','k']).agg(o=('o','first'),h=('h','max'),l=('l','min'),c=('c','last'),v=('v','sum')).reset_index()
V={int(r[0][:10].replace('-','')):float(r[1])/100 for r in get('https://api.upstox.com/v3/historical-candle/NSE_INDEX%7CIndia%20VIX/days/1/2027-01-01/2022-12-01')}
def wk(d): t=pd.Timestamp(str(int(d))); return ((3 if d<20250901 else 1)-t.weekday())%7 or 7
LEAD=None
for u,f in(('NIFTY',1.),('BANKNIFTY',1.2),('SENSEX',1.)):
    b,D,T=prep(index5(u),48,12); vv=pd.Series(V).reindex(D.d.values).ffill().bfill(); iv={d:max(.08,x*f) for d,x in zip(D.d.values,vv.values)}
    if u=='NIFTY': LEAD=pd.Series(b.out.values,index=pd.MultiIndex.from_arrays([b.d,b.k]))
    for cl,c in((1/288.,'even'),(1/75.,'session')): X=setups(b,D,T,lead=LEAD,warm=120,iv=iv,dte=wk if u=='NIFTY' else lambda d:max(3,28-int(d)%100),clock=cl,name=u); table(f'RESULT {u} 2023 on {c}',X,C)
# crypto: 5-minute candles of Binance, day by UTC, held up to 8 hours
def coin(s):
    t0=int(pd.Timestamp('2021-01-01').timestamp()*1000); t1=int(time.time()*1000); js=list(range(t0,t1,300000*1000))
    with ThreadPoolExecutor(8) as ex: rows=[r for x in ex.map(lambda a:raw(f'https://data-api.binance.vision/api/v3/klines?symbol={s}USDT&interval=5m&limit=1000&startTime={a}'),js) for r in (x or [])]
    a=pd.DataFrame([(r[0]//1000,*map(float,r[1:6])) for r in rows],columns=list('tohlcv')).drop_duplicates('t').sort_values('t'); x=pd.to_datetime(a.t,unit='s'); a['d']=x.dt.year*10000+x.dt.month*100+x.dt.day; a['k']=(a.t%86400)//300; return a
LB=None
for s_ in('BTC','ETH'):
    a=coin(s_); print(s_,len(a),flush=True); b,D,T=prep(a[['d','k','o','h','l','c','v']],48,12); r=np.log(D.c/D.c.shift(1)).rolling(20).std().shift(1)*365**.5*1.1; iv={d:float(np.clip(x,.25,1.5)) if x==x else .6 for d,x in zip(D.d.values,r.values)}
    if s_=='BTC': LB=pd.Series(b.out.values,index=pd.MultiIndex.from_arrays([b.d,b.k]))
    X=setups(b,D,T,lead=LB,kmin=12,kmax=287,hold=96,iv=iv,dte=lambda d:1.5,clock=1/288.,cost=(.03,.00014),name=s_); table(f'RESULT {s_} 2021 on',X,C); g=good(X); print('   by year',{int(y):round(float(z['st1.5_6'].mean()),2) for y,z in g.groupby(g.d//10000)}); print('   15 to 20 UTC',s(g[(g.k>=150)&(g.k<240)],'fix6'),s(g[(g.k>=150)&(g.k<240)],'ost1.5_6'),len(g[(g.k>=150)&(g.k<240)]),flush=True)
# commodities: what the contracts of now offer
for u in('CRUDEOIL','NATURALGAS','GOLDM','SILVERM'):
    try:
        d=events.frame(u,'mcx'); x=pd.to_datetime(d.index.values.astype('int64')+19800,unit='s'); m=x.hour*60+x.minute; a=pd.DataFrame(dict(d=x.year*10000+x.month*100+x.day,k=(m-540)//5,o=d.o.values,h=d.h.values,l=d.l.values,c=d.c.values,v=np.nan_to_num(d.fv.values))); a=a.groupby(['d','k']).agg(o=('o','first'),h=('h','max'),l=('l','min'),c=('c','last'),v=('v','sum')).reset_index(); b,D,T=prep(a,48,12); print(u,len(D),'days'); X=setups(b,D,T,warm=25,kmin=6,kmax=162,last=171,name=u); table('RESULT '+u,X,C[:6])
    except Exception as e: print(u,type(e).__name__,str(e)[:100],flush=True)
# thirty stocks
from league.data import India
i=India('none'); i.load(time.time()); big=['HDFCBANK','ICICIBANK','RELIANCE','INFY','BHARTIARTL','LT','ITC','TCS','AXISBANK','SBIN','KOTAKBANK','M&M','BAJFINANCE','HINDUNILVR','SUNPHARMA','MARUTI','NTPC','HCLTECH','TITAN','ULTRACEMCO','TATASTEEL','POWERGRID','ASIANPAINT','ONGC','GRASIM','HINDALCO','TECHM','CIPLA','COALINDIA','JSWSTEEL']
jobs=[]; end=date(2027,1,1)
for n in big:
    a=date(2023,1,1)
    while a<end: b_=min(a+timedelta(days=29),end); jobs.append((n,f"https://api.upstox.com/v3/historical-candle/{quote(i.markets[n]['chart'],safe='')}/minutes/5/{b_}/{a}")); a=b_+timedelta(days=1)
G=collections.defaultdict(list)
def one(j): time.sleep(.9); return j[0],get(j[1])
with ThreadPoolExecutor(6) as ex:
    for n,c in ex.map(one,jobs): G[n]+=c
def mon(d): d=int(d); return max(3,28-d%100) if d%100<25 else 28
Z={'even':[],'session':[]}
for n,c in G.items():
    a=pd.DataFrame([(int(r[0][:10].replace('-','')),(int(r[0][11:13])*60+int(r[0][14:16])-555)//5,*map(float,r[1:6])) for r in c],columns='d k o h l c v'.split()); a=a[(a.k>=0)&(a.k<75)].drop_duplicates(['d','k']); b,D,T=prep(a,48,12); r=np.log(D.c/D.c.shift(1)).clip(-.15,.15).rolling(20).std().shift(1)*252**.5*1.15; iv={d:float(np.clip(x,.15,1.)) if x==x else .25 for d,x in zip(D.d.values,r.values)}
    for cl,k in((1/288.,'even'),(1/75.,'session')): Z[k].append(setups(b,D,T,lead=LEAD,warm=120,iv=iv,dte=mon,clock=cl,cost=(.02,1e-5),name=n))
for k,z in Z.items(): z=pd.concat(z); table(f'RESULT 30 stocks 2023 on {k}',z,C); g=good(z); print('   wide stop (>50 bp)',len(g[g.st>50]),s(g[g.st>50],'fix6'),s(g[g.st>50],'ost1.5_6'),flush=True)
