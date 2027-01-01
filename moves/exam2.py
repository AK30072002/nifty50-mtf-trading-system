"""Open interest as an obstacle: the strike in front of price with the most open calls (or puts), and the one where most were added today."""
from exam import *
def walls(O,t,p,s,A,d0,g):
    """distance to the strike ahead with the most open interest of the sellers in the way, and with the most added today; the same behind"""
    ahead,behind=('CE','PE') if s>0 else ('PE','CE'); r={}
    for nm,y,sg in (('a',ahead,s),('b',behind,-s)):
        best=(0,None); add=(0,None); tot=0
        for (k,w),d in O.items():
            if w!=y or sg*(k-p)<-.1*A or abs(k/p-1)>.04: continue
            ix=d.index.values; i=np.searchsorted(ix,t,side='right')-1
            if i<0 or t-ix[i]>3600: continue
            v=d.oi.values[i]; j=np.searchsorted(ix,d0,side='right')-1; w0=d.oi.values[max(j,0)]; tot+=v
            if v>best[0]: best=(v,k)
            if v-w0>add[0]: add=(v-w0,k)
        if best[1] is not None: r['w'+nm]=abs(best[1]-p)/A
        if add[1] is not None: r['f'+nm]=abs(add[1]-p)/A; r['fs'+nm]=add[0]/max(tot,1)
    return r
def line(n,x,y='c60_'):
    z=x[y].dropna(); return f'{z.mean():+.2f}±{z.sem():.2f} n{len(z)}' if len(z)>5 else '-'
if __name__=='__main__':
    R=[]; events.chain=lambda *a:None; T0=time.time()
    S=sorted({re.match(r'O_(.+)_2027',os.path.basename(f))[1] for h in('hist/','more/') for f in glob.glob(h+'O_*_2027-01-25_*')})
    gr=lambda u:'index' if u in('NIFTY','BANKNIFTY','SENSEX','FINNIFTY','MIDCPNIFTY') else 'mcx' if u in('CRUDEOIL','NATURALGAS','GOLDM','SILVERM') else 'stock'
    for u,g in [(u,gr(u)) for u in S]+[('BTC','crypto'),('ETH','crypto')]:
        out=[]; events.rd=rd2; events.run(u,g,out); E=pd.DataFrame(out); E=E[E.t>=T('2026-11-09')].reset_index(drop=True)
        if g=='crypto':
            by=delta(u); ends=np.array(sorted(by)); pick=lambda t:(by[ends[i]] if (i:=np.searchsorted(ends,t+5*3600))<len(ends) and ends[i]-t<30*3600 else None)
        else: O=opts2(u); pick=lambda t:O
        f=[]
        for r in E.itertuples():
            OO=pick(r.t); d0=(r.t+19800)//86400*86400-19800+(555*60 if g in('index','stock') else 540*60 if g=='mcx' else 0)+900
            if g=='crypto': d0=r.t-6*3600
            f.append({**((chg(OO,r.t,r.p,7) if OO else None) or {}),**(walls(OO,r.t,r.p,r.s,r.A,d0,g) if OO else {})})
        E=pd.concat([E,pd.DataFrame(f,index=E.index)],axis=1)
        if 'wa' not in E: continue
        E=E[E.wa.notna()|E.fa.notna()]; P=prem(u,g,E,pick if g=='crypto' else O,events.frame(u,g)); R.append(E.join(P)); print(u,len(E),end=' ',flush=True)
    R=pd.concat(R,ignore_index=True); R['c60_']=R.c60.clip(-5,5); R['c30_']=R.c30.clip(-5,5); R['d']=day(R.t).date.astype(str)
    G={'NIFTY+BN':R.u.isin(['NIFTY','BANKNIFTY']),'other idx':R.u.isin(['SENSEX','FINNIFTY','MIDCPNIFTY']),'stocks':R.g=='stock','mcx':R.g=='mcx','crypto':R.g=='crypto'}
    def rule(n,q,y='c60_'): print(f'{n:46s}',' | '.join(f'{k}: {line(n,R[w&q],y)}' for k,w in G.items()),' | all',line(n,R[q],y))
    for y in ('c30_','c60_'):
        print('\n==',y,'in usual 5-minute candles')
        rule('all',R.t>0,y)
        for nm,c in (('most open, ahead','wa'),('most added today, ahead','fa'),('most open, behind','wb'),('most added today, behind','fb')):
            for a,b in ((-1,1),(1,3),(3,6),(6,999)): rule(f'{nm}: {max(a,0)} to {b} candles away',R[c].between(a,b,inclusive='right'),y)
        tre=(R.tr==1)&(R.vw>0); free=R.near>1
        rule('trend',tre,y); rule('no gap zone within 1 candle',free,y); rule('gap zone within 1 candle',~free,y); rule('trend, no gap zone ahead',tre&free,y); rule('trend, no zone, no OI wall within 1',tre&free&~(R.wa<=1)&~(R.fa<=1),y); rule('trend, no zone, no OI wall within 3',tre&free&~(R.wa<=3)&~(R.fa<=3),y)
    L='lock +1 1/3, no target'; 
    print('\n== result after costs with real premiums, in units of the risk')
    tre=(R.tr==1)&(R.vw>0); free=R.near>1
    for nm in ('wait for 2 stops',L,'lock: from +0.5, give back 1/3'):
        y=nm+'|r'; print(nm); rule('all',R.t>0,y); rule('trend',tre,y); rule('trend, no gap zone ahead',tre&free,y); rule('trend, no zone, no OI wall within 1',tre&free&~(R.wa<=1)&~(R.fa<=1),y); rule('trend, no zone, no OI wall within 3',tre&free&~(R.wa<=3)&~(R.fa<=3),y); rule('the rest (zone ahead or against trend)',~(tre&free),y)
