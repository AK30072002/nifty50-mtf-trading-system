"""The finished program with only the idea "Out of the usual range" on NIFTY, 2023 to today: real one-minute prices, option prices calculated from the VIX of that day, all costs."""
import sys, collections, json, time, subprocess, urllib.request
sys.path.insert(0,'lg')
import numpy as np, pandas as pd
PARTS=[(20221201,20231231),(20231201,20241231),(20241201,20251231),(20251201,20270101)]
def vix():
    q=urllib.request.Request('https://api.upstox.com/v3/historical-candle/NSE_INDEX%7CIndia%20VIX/days/1/2027-01-01/2022-11-01',headers={'Accept':'application/json','User-Agent':'Mozilla/5.0'}); return {int(r[0][:10].replace('-','')):float(r[1]) for r in json.loads(urllib.request.urlopen(q,timeout=60).read())['data']['candles']}
def part(A,B):
    import events; events.chain=lambda *a:None
    from exam import rd2; events.rd=rd2
    import sim as S; from sim import Sim
    from league import engine; from league.engine import Engine; from league.market import Bar; from league.clock import ist; from league.accounts import OWN, EXTRA
    OWN.clear(); EXTRA.clear(); engine.MODELS=('model',); engine.ASK={g:[x for x in v if x[0] in('usual_range','coin')] for g,v in engine.ASK.items()}
    d=events.frame('NIFTY','index'); x=pd.to_datetime(d.index.values.astype('int64')+19800,unit='s'); a=pd.DataFrame(dict(d=x.year*10000+x.month*100+x.day,m=x.hour*60+x.minute,t=d.index.values.astype(float),o=d.o.values,h=d.h.values,l=d.l.values,c=d.c.values,v=np.nan_to_num(d.fv.values))); a=a[(a.d>=A)&(a.d<=B)&(a.m>=555)&(a.m<930)].sort_values('t')
    from league.options import Quote, price
    def quotes(self,cs):      # all the time value of a day is lost while the market is open, as real premiums showed
        out={}; n=self.now; day0=(n+19800)//86400*86400-19800; part=min(1.,max(0.,(day0+55800-n)/22500))
        for c in cs:
            k=c.key.split("|")[0]; q=price(self.price[k],c.strike,((c.expiry-day0)//86400+part)/365,S.VOL[self.groups[k]],c.call); h=max(.05,q*self.spread/2)
            out[c.key]=Quote(n,[(max(.05,q-h),500.)] if q>.1 else [],[(q+h,500.)],q,1000.)
        return out
    Sim.quotes=quotes
    import os; far=int(os.environ.get('FAR','5')); from league.options import Contract
    def contracts(self,key,side,spot,minutes,now):
        g=self.gap[key]; end=((now+19800)//86400+far)*86400+36000; mid=round(spot/g)*g
        return [Contract(f"{key}|{mid+i*g*side:g}|{'C' if side>0 else 'P'}|{end:.0f}",f"{key} {mid+i*g*side:g}",side>0,mid+i*g*side,end,'nse',self.lot[key],1.0,self.lot[key]) for i in range(-1,5)]
    Sim.contracts=contracts
    V=vix(); do=a.groupby('d').o.first(); q=a[(a.m-555)%15==14].assign(k=lambda x:(x.m-555)//15+1); q['mv']=(q.c/q.d.map(do)-1).abs(); w=q.pivot_table(index='d',columns='k',values='mv').reindex(columns=range(1,26)).rolling(14,min_periods=10).mean().shift(1)
    ways={d:(np.arange(0,376,15.),np.r_[0.,r.values]) for d,r in w.iterrows() if not np.isnan(r.values).any()}
    bars=[Bar(float(t),o,h,l,c,max(vv,1.),.5*max(vv,1.),1e6) for t,o,h,l,c,vv in a[['t','o','h','l','c','v']].values.tolist()]; day=dict(zip(a.t.astype(float),a.d)); ds=sorted(set(a.d)); warm=set(ds[:8]); lot=65
    sim=Sim({'NIFTY':'index'},{'NIFTY':bars},{'NIFTY':50},{'NIFTY':lot},.008); e=Engine(lambda:sim.now); S.VOL['index']=.14; e.add(sim,'NIFTY','index','NIFTY',[b for b in bars if day[b.t] in warm]); m=e.markets['NIFTY']; cur=None; R=[]; old=14.
    def close():
        for x in e.finished:
            g=e.ways.get(x.id)
            if g and 'plain' in g: R.append([x.rule,x.side,round(x.ts),round(x.points/x.stop,4),*(round(float(g.get(k,np.nan)),3) for k in('plain','quick','run','lock'))])
    for b in bars:
        d=day[b.t]
        if d in warm: continue
        if d!=cur:
            if cur is not None: close(); e.end_day(); e.new_day(b.t)
            else: e.day=ist(b.t).date()
            cur=d; m.way=ways.get(d); old=V.get(d,old); S.VOL['index']=old/100
        for now,got in sim.looks({'NIFTY':b},b.t): e.step(now,got)
    close(); json.dump(R,open(f'uro_{A}_{far}.json','w')); print(A,'signals',len(R),'known days',len(ways),dict(e.errors),e.last_error,flush=True)
if __name__=='__main__':
    if len(sys.argv)>2: part(int(sys.argv[1]),int(sys.argv[2])); sys.exit()
    import os
    def say(n,x):
        out=[]
        for k in [k for k in("plain","quick","run","lock") if x[k].notna().sum()>2]:
            v=x[k].clip(-2,8).dropna(); g=x[k].clip(-2,8).groupby(x.d.dt.date).mean().dropna(); out.append(f"{k} {v.mean():+.3f} (±{2*g.std()/len(g)**.5:.3f}) won {(v>0).mean():.0%}")
        print(n,len(x),'cost',round(x.cost.median(),3),' | '.join(out))
    for group in ((3,7),(14,28),(45,)):
        ps=[subprocess.Popen([sys.executable,'uro.py',str(a),str(b)],env={**os.environ,'FAR':str(f)}) for f in group for a,b in PARTS[:2]]; [p.wait() for p in ps]
        ps=[subprocess.Popen([sys.executable,'uro.py',str(a),str(b)],env={**os.environ,'FAR':str(f)}) for f in group for a,b in PARTS[2:]]; [p.wait() for p in ps]
        for f in group:
            R=[r for a,_ in PARTS for r in json.load(open(f'uro_{a}_{f}.json'))]; D=pd.DataFrame(R,columns=['rule','s','ts','cost','plain','quick','run','lock']).drop_duplicates(['rule','ts']); D['d']=pd.to_datetime(D.ts+19800,unit='s'); D=D[D.d>='2023-01-01']
            for r,x in D.groupby('rule'): say(f'RESULT {f} days left, {r}',x)
            x=D[D.rule!='coin']; print('   ',' '.join(f"{y}: {z.plain.clip(-2,8).mean():+.2f}" for y,z in x.groupby(x.d.dt.year)),flush=True)
