"""The whole program with all ideas on NIFTY and Bank NIFTY, 2023 to today, option prices calculated. What do the signals earn inside and outside the noise area?"""
import sys, os, subprocess, time, collections, json, gzip
import numpy as np, pandas as pd
PARTS=[(20230102,20231231),(20240101,20241231),(20250101,20251231),(20260101,20270101)]
def part(A,B):
    import events; events.chain=lambda *a:None
    from exam import rd2; events.rd=rd2
    from sim import Sim; from league.engine import Engine; from league import engine; from league.market import Bar; from league.clock import ist; from league.accounts import OWN
    OWN.clear(); engine.MODELS=('model',)
    bars={}; names=('NIFTY','BANKNIFTY')
    for u in names:
        d=events.frame(u,'index'); x=pd.to_datetime(d.index.values.astype('int64')+19800,unit='s'); dd=x.year*10000+x.month*100+x.day; d=d[(dd>=A)&(dd<=B)]
        bars[u]=[Bar(float(t),*map(float,r),1.0,.5,1e6) for t,r in zip(d.index.values,d[['o','h','l','c']].values.tolist())]
    sim=Sim({u:'index' for u in names},bars,{'NIFTY':50,'BANKNIFTY':100},{'NIFTY':65,'BANKNIFTY':30},.008)
    days=sorted({int(b.t//86400) for b in bars['NIFTY']}); warm=set(days[:8]); e=Engine(lambda:sim.now)
    for k in names: e.add(sim,k,'index',k,[b for b in bars[k] if int(b.t//86400) in warm])
    by=collections.defaultdict(dict)
    for k,bs in bars.items():
        for b in bs:
            if int(b.t//86400) not in warm: by[b.t][k]=b
    cur=None; t0=time.time(); out=gzip.open(f'rows_{A}.gz','wt'); n=0
    def close():
        nonlocal n
        for f in e.finished:
            w=e.ways.get(f.id)
            if w and 'plain' in w and f.rule!='coin': out.write(json.dumps([f.rule,f.speed,f.market,f.side,round(f.ts),round(f.points/f.stop,4),*(round(float(w.get(k,np.nan)),3) for k in('plain','quick','run','lock'))])+'\n'); n+=1
    for t in sorted(by):
        d=ist(t).date()
        if cur is None: e.day=d
        elif d!=cur: close(); e.end_day(); e.new_day(t)
        cur=d
        for now,got in sim.looks(by[t],t): e.step(now,got)
        if time.time()-t0>3000: print('stopped at',ist(t)); break
    close(); out.close(); print(A,'signals',n,'seconds',round(time.time()-t0),'errors',dict(e.errors),e.last_error,flush=True)
if len(sys.argv)>2: part(int(sys.argv[1]),int(sys.argv[2])); sys.exit()
ps=[subprocess.Popen([sys.executable,'rep.py',str(a),str(b)]) for a,b in PARTS]; [p.wait() for p in ps]
import events; events.chain=lambda *a:None
from exam import rd2; events.rd=rd2; from na import states
R=[json.loads(l) for a,_ in PARTS for l in gzip.open(f'rows_{a}.gz','rt')]; D=pd.DataFrame(R,columns=['rule','speed','u','s','ts','cost','r','quick','run','lock'])
for k in('r','quick','run','lock'): D[k]=D[k].clip(-2,8)
x=pd.to_datetime(D.ts+19800,unit='s'); D['d']=x.dt.year*10000+x.dt.month*100+x.dt.day; D['m']=x.dt.hour*60+x.dt.minute; NO=[]
for u in('NIFTY','BANKNIFTY'):
    d=events.frame(u,'index'); x=pd.to_datetime(d.index.values.astype('int64')+19800,unit='s'); a=states(pd.DataFrame(dict(d=x.year*10000+x.month*100+x.day,m=x.hour*60+x.minute,o=d.o.values,h=d.h.values,l=d.l.values,c=d.c.values)))
    a['noise']=np.where(a.c>a.up,1,np.where(a.c<a.dn,-1,0)); a['m']+=1; NO.append(a[['d','m','noise']].assign(u=u))
NO=pd.concat(NO); D=D.merge(NO,on=['u','d','m'],how='left').merge(NO[NO.u=='NIFTY'][['d','m','noise']].rename(columns={'noise':'nn'}),on=['d','m'],how='left'); D['noise']*=D.s; D['nn']*=D.s; D['y']=D.d//10000
def se(x,k='r'): q=(x[k]-x[k].mean()).groupby(x.d).sum(); return (q**2).sum()**.5/len(x)
def line(n,g,k='r'): print(f'{n:40s} n {len(g):6d} days {g.d.nunique():4d} won {(g[k]>0).mean():.0%} avg {g[k].mean():+.3f} ±{se(g,k):.3f} | '+' '.join(f'{y}:{z[k].mean():+.2f}' for y,z in g.groupby('y')))
line('all',D)
for v in(-1,0,1): line(f'own noise area {v}',D[D.noise==v]); line('    long candles',D[(D.noise==v)&(D.speed==2)])
B=D[(D.noise==1)&(D.nn==1)]; line('both',B); L=B[(B.speed==2)&(B.cost<.2)]; line('both, long candles, cost under .2',L); line('   the same, premium lock',L,'lock'); line('   the same, follows',L,'run')
line('all long candles cost under .2',D[(D.speed==2)&(D.cost<.2)])
for u in('NIFTY','BANKNIFTY'): line(u+' outside',D[(D.noise==1)&(D.u==u)]); line(u+' outside, long, cheap',D[(D.noise==1)&(D.u==u)&(D.speed==2)&(D.cost<.2)])
for s in(1,-1): line(f'outside, side {s}',D[(D.noise==1)&(D.s==s)])
