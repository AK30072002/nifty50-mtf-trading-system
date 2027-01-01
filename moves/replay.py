"""The finished program on real prices, real premiums and real open interest, with its own accounts of 50,000 rupees."""
import sys; kind=sys.argv[1]
import events; events.chain=lambda *a:None
from exam import rd2, opts2, delta, exits
from base import *
import json, collections, warnings; warnings.filterwarnings('ignore')
from league import engine, accounts
from league.engine import Engine
from league.market import Bar
from league.options import Contract, Quote
from league.strategies import RULES
from league.clock import is_open, ist
from dataclasses import replace
events.rd=rd2
G={'index':['NIFTY','BANKNIFTY','SENSEX','MIDCPNIFTY','FINNIFTY'],'stock':sorted({re.match(r'O_(.+)_2027',os.path.basename(f))[1] for h in('hist/','more/') for f in glob.glob(h+'O_*_2027-01-25_*')}-{'NIFTY','BANKNIFTY','SENSEX','MIDCPNIFTY','FINNIFTY','CRUDEOIL','NATURALGAS','GOLDM','SILVERM'}),'mcx':['CRUDEOIL','NATURALGAS','GOLDM','SILVERM'],'crypto':['BTC','ETH']}[kind]
LOT=dict(NIFTY=65,BANKNIFTY=30,SENSEX=20,MIDCPNIFTY=120,FINNIFTY=60,CRUDEOIL=10,NATURALGAS=250,GOLDM=10,SILVERM=5)
for r in json.load(open('hist/lots.json')):
    m=re.match(r'F_(.+)_0$',r['name'])
    if m and kind=='stock': LOT[m[1]]=r['lot']
STALE='stale' in sys.argv; HALF=dict(SENSEX=.003,MIDCPNIFTY=.005,FINNIFTY=.01)
SP={'index':.0015,'stock':.009,'mcx':.006,'crypto':.008}[kind]
A=T('2026-11-09') if kind!='crypto' else T('2026-11-16'); W=A-9*86400
if kind=='stock': A=T('2026-11-17'); W=T('2026-11-03')
if kind=='mcx': A=T('2026-12-01'); W=T('2026-11-18')
way=sys.argv[2] if len(sys.argv)>2 else 'lock'
if way=='target': RULES['sudden_move']=replace(RULES['sudden_move'],lock=False)
engine.ASK.update({g:[x for x in v if x[0]=='sudden_move'] for g,v in engine.ASK.items()})
class Src:
    now=0.; price={}; i=0; path={}
    def __init__(s):
        s.c={}; s.a={}
        for u in G:
            if kind=='crypto':
                for end,O in delta(u).items():
                    for (k,y),d in O.items(): s._add(u,k,y,d,end,'delta',(.001 if u=='BTC' else .01)*85,(.001 if u=='BTC' else .01))
            else:
                end=T({'mcx':'2027-01-15 23:00'}.get(kind,'2027-01-25 15:30'))
                for (k,y),d in opts2(u).items(): s._add(u,k,y,d,end,'mcx' if kind=='mcx' else 'bse' if u=='SENSEX' else 'nse',LOT[u],0.)
    def _add(s,u,k,y,d,end,v,w,coin):
        c=Contract(f'{u}|{k:g}|{y}|{end}',f'{u} {k:g} {y}',y=='CE',k,end,v,w,1.,coin); s.c[c.key]=(c,d.index.values.astype('int64'),d[['o','h','l','c','oi','v']].values if 'oi' in d else None)
        s.a.setdefault((u,y=='CE'),[]).append(c.key)
    def row(s,key,t):
        c,ix,v=s.c[key]; i=np.searchsorted(ix,t,side='right')-1
        return (None,0) if i<0 or t-ix[i]>600 else (v[i],ix[i])
    def contracts(s,key,side,spot,minutes,now):
        x=[s.c[k][0] for k in s.a.get((key,side>0),[]) if s.c[k][0].expiry>now+minutes*60+(3*3600 if kind=='crypto' else 20*3600) and abs(s.c[k][0].strike/spot-1)<.05]
        ends=sorted({c.expiry for c in x})[:1]; return sorted((c for c in x if c.expiry in ends),key=lambda c:abs(c.strike-spot))[:6]
    def quotes(s,cs):
        out={}; t=int(s.now//60*60)
        for c in cs:
            v,at=s.row(c.key,t)
            if v is None: continue
            u=c.key.split('|')[0]
            if at==t:
                up=s.path.get(u,True); up=up if c.call else not up
                p=[v[0],v[1] if up else v[2],v[2] if up else v[1],v[3]][s.i]
            else: p=v[3]
            if p>0: sp=HALF.get(u,SP); fresh=at==t and (kind=='crypto' or STALE or v[5]>0); out[c.key]=Quote(s.now if fresh or STALE else s.now-60,[(p*(1-sp),1e6)],[(p*(1+sp),1e6)],p,v[4] if v[4]==v[4] else 0.)
        return out
    def strikes(s,u,t,p):
        r=({},{})
        for j,y in enumerate((True,False)):
            x=[s.c[k][0] for k in s.a.get((u,y),[])]; x=[c for c in x if c.expiry>t+5*3600]; e=min((c.expiry for c in x),default=0)
            for c in x:
                if c.expiry==e and abs(c.strike/p-1)<.05:
                    v,at=s.row(c.key,t-60)
                    if v is None:
                        ix=s.c[c.key][1]; i=np.searchsorted(ix,t-60,side='right')-1; v=s.c[c.key][2][i] if i>=0 and t-ix[i]<4*3600 else None
                    if v is not None and v[4]>0: r[j][c.strike]=float(v[4])
        return r
src=Src(); e=Engine(lambda:src.now); by=collections.defaultdict(dict); T0=time.time()
for u in G:
    d=events.frame(u,kind)
    if d is None: print('no',u); continue
    d=d[d.index>=W]; hist=[]
    for r in d.itertuples():
        b=Bar(float(r.Index),r.o,r.h,r.l,r.c,0. if r.fv!=r.fv else r.fv,(r.buy if r.buy==r.buy else (0 if r.fv!=r.fv else r.fv)/2),0. if getattr(r,'oi',0)!=getattr(r,'oi',0) else getattr(r,'oi',0.))
        if r.Index<A: hist.append(b)
        else: by[r.Index][u]=b
    src.now=A; e.add(src,u,kind,u,hist)
print(kind,way,len(G),'markets',len(by),'minutes',round(time.time()-T0),flush=True)
trades=[]; sig=[]; cur=None; val=[]
for t in sorted(by):
    day_=ist(t).date() 
    if cur is None: e.day=day_
    elif day_!=cur:
        trades+=e.trades; sig+=e.finished; e.trades=[]; e.finished=[]; e.ways={}; e.log={}
        for a in e.accounts.values(): a.day=0.
        e.fired={}; e.day=day_
    cur=day_
    if (t//60)%5==0 or kind=='index':
        for u in by[t]:
            m=e.markets[u]; c,p=src.strikes(u,t,m.price or by[t][u].o)
            if c and p: src.now=t+1; e.sold(t+1,u,c,p)
    for i in range(4):
        got={}
        for u,b in by[t].items():
            up=abs(b.h-b.o)<abs(b.o-b.l); src.path[u]=up; path=[b.o,b.h if up else b.l,b.l if up else b.h,b.c]; seen=path[:i+1]
            got[u]=dict(bars=[Bar(b.t,b.o,max(seen),min(seen),path[i],b.v*(i+1)/4,b.buy*(i+1)/4,b.oi)],book=0.)
        src.i=i; src.now=t+14*i+5; e.step(src.now,got)
trades+=e.trades; sig+=e.finished+e.following
acc=next(a for (w,p),a in e.accounts.items() if w=='sudden_move' and p==accounts.POOL[kind])
mine=[x for x in trades if x.who=='sudden_move']
n=np.array([x.net for x in mine]); R=np.array([x.net/x.risk for x in mine])
print(f'\n@@@ {kind} {way}: account {acc.value:,.0f} (start 50,000) | signals {len(sig)} | trades {len(mine)} won {(n>0).mean():.0%} average {R.mean():+.3f} of the risk (±{R.std()/max(1,len(R))**.5:.3f}) | average win {n[n>0].mean():,.0f} average loss {n[n<=0].mean():,.0f} | costs {sum(x.costs for x in mine):,.0f} | reasons {dict(collections.Counter(x.reason for x in mine))} | faults {dict(e.errors)} {e.last_error} | {round(time.time()-T0)} s')
print('why not bought',e.said.most_common(6))
w=collections.defaultdict(list); [w[ist(x.ts_in).strftime('%d %b')].append(x.net) for x in mine]; print('days ahead',sum(sum(v)>0 for v in w.values()),'of',len(w),'worst day',round(min(map(sum,w.values()))),'best day',round(max(map(sum,w.values()))))
u=collections.defaultdict(list); [u[x.market].append(x.net) for x in mine]; print({k:(len(v),round(sum(v))) for k,v in sorted(u.items(),key=lambda z:-sum(z[1]))})
for x in [x for x in mine if x.market in('NIFTY',) and ist(x.ts_in).strftime('%m-%d')>='12-29' or x.market=='NIFTY' and ist(x.ts_in).year==2027]: print(ist(x.ts_in).strftime('%d %b %H:%M:%S'),ist(x.ts_out).strftime('%H:%M:%S'),x.contract,x.lots,f'{x.pay:.1f} -> {x.got:.1f}',round(x.net),x.reason,'|',x.why)
for x in mine[:3]: print(ist(x.ts_in).strftime('%d %b %H:%M:%S'),ist(x.ts_out).strftime('%H:%M:%S'),x.contract,x.lots,f'{x.pay:.1f} -> {x.got:.1f}',round(x.net),x.reason,'|',x.why)
print('signals',[ist(f.ts).strftime('%d%b%H:%M')+('+' if f.side>0 else '-') for f in sig if f.market in('NIFTY','BTC','CRUDEOIL','SBIN')][:60])
