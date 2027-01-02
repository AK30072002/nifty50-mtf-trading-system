"""The live signals of 30 December to 1 January (real premiums, all costs): does it matter on which side of its noise area the market stands?"""
import sys; import events; events.chain=lambda *a:None
from exam import rd2; events.rd=rd2; from base import *
import urllib.request, io, gzip
B='https://raw.githubusercontent.com/AK30072002/option-strategy-league/results/signals/'
S=pd.concat([pd.read_csv(io.BytesIO(gzip.decompress(urllib.request.urlopen(B+f'{d}.csv.gz').read()))).assign(day=d) for d in ('2026-12-29','2026-12-30','2026-12-31','2027-01-01')])
S=S[(S.strategy!='coin')&S.result_own_target.notna()]; S['r']=(S.result_own_target/S.planned_loss).clip(-2,8); S['s']=np.where(S.side=='call',1,-1); S['t']=(pd.to_datetime(S.time).astype('datetime64[s]').astype('int64')-19800)//60*60
def noise(u,g):
    d=events.frame(u,g)
    if d is None or len(d)<3000: return None
    a=d.reset_index()[['t','o','c']].astype(float); a['t']=a.t.astype('int64'); sh=19800 if g!='crypto' else 0; a['d']=(a.t+sh)//86400; a['m']=((a.t+sh)%86400)//60; q=a.groupby('d').agg(do=('o','first'),pc=('c','last')); q['pc']=q.pc.shift(1); a=a.merge(q,left_on='d',right_index=True)
    a['mv']=(a.c/a.do-1).abs(); z=a.pivot_table(index='d',columns='m',values='mv').rolling(14,min_periods=8).mean().shift(1).stack().rename('sig').reset_index(); a=a.merge(z,on=['d','m'],how='left').sort_values('t')
    up=np.maximum(a.do,a.pc)*(1+a.sig); dn=np.minimum(a.do,a.pc)*(1-a.sig); x=pd.Series(np.where(a.c>up,1,np.where(a.c<dn,-1,0)),index=a.t+60); return x[~x.index.duplicated()]
def put(S,n,col):
    i=np.searchsorted(n.index.values,S.t.values,side='right')-1; ok=(i>=0)&(S.t.values-n.index.values[np.maximum(i,0)]<1200); return np.where(ok,n.values[np.maximum(i,0)],np.nan)
G={'NIFTY':'index','BANKNIFTY':'index','SENSEX':'index','BTC':'crypto','ETH':'crypto','CRUDEOIL':'mcx','NATURALGAS':'mcx','GOLDM':'mcx','SILVERM':'mcx'}
S['pool']=np.where(S.market.isin(['BTC','ETH']),'crypto',np.where(S.market.isin(['CRUDEOIL','NATURALGAS','GOLDM','SILVERM','GOLD','SILVER']),'commodity','india')); S['own']=np.nan; S['nn']=np.nan
N=noise('NIFTY','index'); i=S.pool=='india'; S.loc[i,'nn']=put(S[i],N,'nn')
for u in S.market.unique():
    try: n=noise(u,G.get(u,'stock'))
    except Exception as e: n=None
    if n is not None: i=S.market==u; S.loc[i,'own']=put(S[i],n,'own')
S['own']*=S.s; S['nn']*=S.s
def line(n,g): print(f'{n:46s} n {len(g):6d} won {(g.r>0).mean():.0%} avg {g.r.mean():+.3f} | '+' '.join(f'{d[5:]} {x.r.mean():+.2f} ({len(x)})' for d,x in g.groupby('day'))) if len(g)>9 else print(n,len(g))
for p in('india','commodity','crypto'):
    x=S[S.pool==p]; print('\n##',p,x.own.notna().mean().round(2)); line('all',x)
    for v in(-1,0,1): line(f'own noise area {v}',x[x.own==v]); line(f'   long candles',x[(x.own==v)&(x.candles=='slow')])
    if p=='india':
        for v in(-1,0,1): line(f'NIFTY noise area {v}',x[x.nn==v]); line(f'   long candles',x[(x.nn==v)&(x.candles=='slow')])
        line('both with it',x[(x.nn==1)&(x.own==1)]); line('both, long candles',x[(x.nn==1)&(x.own==1)&(x.candles=='slow')]); line('   indices only',x[(x.own==1)&x.market.isin(['NIFTY','BANKNIFTY','SENSEX'])])
        for s,n in((1,'calls'),(-1,'puts')): line('both, '+n,x[(x.nn==1)&(x.own==1)&(x.s==s)])
f=lambda x:(pd.to_datetime(x+19800,unit='s')).strftime('%d %b %H:%M'); print('\nNIFTY outside its area:'); z=N[N.index>=T('2026-12-29')]; c=np.flatnonzero(np.diff(z.values)!=0); [print('  ',f(z.index[k+1]),z.values[k],'->',z.values[k+1]) for k in c[:60]]
