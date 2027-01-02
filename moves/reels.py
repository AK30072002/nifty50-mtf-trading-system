"""The rules of the recording of 2 January on 2023 to today."""
import sys; sys.path.insert(0,'lg')
import events; events.chain=lambda *a:None
from exam import rd2; events.rd=rd2
import numpy as np,pandas as pd,json,time,collections,urllib.request,urllib.error
from datetime import date,timedelta
from concurrent.futures import ThreadPoolExecutor
import t23c,prem,prem2,itm,obfvg
from urllib.parse import quote
UA={'Accept':'application/json','User-Agent':'Mozilla/5.0'}
def get(u):
    for i in range(8):
        try: return json.loads(urllib.request.urlopen(urllib.request.Request(u,headers=UA),timeout=40).read())['data']['candles']
        except urllib.error.HTTPError as e:
            if e.code==429: time.sleep(20*(i+1)); continue
            if e.code in(400,404): return []
            time.sleep(3)
        except Exception: time.sleep(3)
    return []
d=events.frame('NIFTY','index'); x=pd.to_datetime(d.index.values.astype('int64')+19800,unit='s'); nf=pd.DataFrame(dict(d=x.year*10000+x.month*100+x.day,m=x.hour*60+x.minute,o=d.o.values,h=d.h.values,l=d.l.values,c=d.c.values,fc=d.fc.values if 'fc' in d else np.nan)); nf=nf[(nf.m>=555)&(nf.m<930)&(nf.d>=20230101)].sort_values(['d','m']).drop_duplicates(['d','m']).reset_index(drop=True)
V={int(r[0][:10].replace('-','')):float(r[1]) for r in get('https://api.upstox.com/v3/historical-candle/NSE_INDEX%7CIndia%20VIX/days/1/2027-01-01/2022-12-01')}; nf['vx']=nf.d.map(V).ffill().bfill(); print('NIFTY days',nf.d.nunique(),nf.d.min(),nf.d.max(),'vix',len(V),'future known',round(nf.fc.notna().mean(),2),flush=True)
from league.data import India
i=India('none'); i.load(time.time()); big=['HDFCBANK','ICICIBANK','RELIANCE','INFY','BHARTIARTL','LT','ITC','TCS','AXISBANK','SBIN','KOTAKBANK','M&M','BAJFINANCE','HINDUNILVR','SUNPHARMA','MARUTI','NTPC','HCLTECH','TITAN','ULTRACEMCO','TATASTEEL','POWERGRID','ASIANPAINT','ONGC','GRASIM','HINDALCO','TECHM','CIPLA','COALINDIA','JSWSTEEL']
jobs=[]; end=date(2027,1,1)
for n in big:
    if n not in i.markets: print('missing',n); continue
    a=date(2023,1,1)
    while a<end: b=min(a+timedelta(days=29),end); jobs.append((n,f"https://api.upstox.com/v3/historical-candle/{quote(i.markets[n]['chart'],safe='')}/minutes/5/{b}/{a}")); a=b+timedelta(days=1)
t0=time.time(); G=collections.defaultdict(list)
def one(j): time.sleep(.9); return j[0],get(j[1])
with ThreadPoolExecutor(6) as ex:
    for n,c in ex.map(one,jobs): G[n]+=c
print(len(jobs),'requests',round(time.time()-t0),'s',{n:len(c) for n,c in G.items()},flush=True)
U={}
for n,c in G.items():
    if not c: continue
    q=pd.DataFrame([(int(r[0][:10].replace('-','')),int(r[0][11:13])*60+int(r[0][14:16]),float(r[1]),float(r[4])) for r in c],columns=['d','m','o','c']); q=q[(q.m>=555)&(q.m<930)]; q['k']=(q.m-555)//5; q=q.drop_duplicates(['d','k']).set_index(['d','k']); U[n]=np.sign(q.c-q.o)
a,b=t23c.prepare(nf,U); print('stocks per candle',b.n.describe()[['min','50%','max']].tolist(),flush=True)
for lev in(.8,.85,.9): t23c.say(f'RESULT stocks {lev:.0%} 2023 on,',t23c.trade(a,b,t23c.signals(b,lev,20),[a[y].values for y in 'ohlc'],a.vx.values))
# against the day: the reversal the reel speaks of
br=pd.Series(np.where((b.upn>=.85)&(b.n>=20),1,np.where((b.dnn>=.85)&(b.n>=20),-1,0)),index=b.index); t23c.say('RESULT reversal 85% 2023 on,',t23c.trade(a,b,br.where(br==-b.day,0),[a[y].values for y in 'ohlc'],a.vx.values))
big_=pd.Series(np.sign(b.mv)*(b.mv.abs()>=.8),index=b.index).fillna(0).astype(int); t23c.say('RESULT large candle without 85% 2023 on,',t23c.trade(a,b,big_.where((br==0)&(big_==b.day),0),[a[y].values for y in 'ohlc'],a.vx.values))
print('--- 50 points',flush=True); itm.itm(nf)
print('--- premium rules',flush=True)
for clock in('even','session'): prem2.main(nf,clock,3,'2023 on')
print('--- block or gap',flush=True)
for tf in(5,15,30): obfvg.say(f'NIFTY {tf} min 2023 on',obfvg.run(nf,tf,'N'))
