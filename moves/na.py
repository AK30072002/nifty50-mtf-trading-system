"""The published intraday momentum rule ("noise area", Zarattini, Aziz, Barbon 2024) on our markets, price only. Checked every half hour; out when price falls back to the edge or the day's average, at the latest before the close."""
import sys, os, glob
import numpy as np, pandas as pd, warnings; warnings.filterwarnings('ignore')
LOCAL=len(sys.argv)>1 and sys.argv[1]=='local'
def states(a,n=14):
    """a: d,m,o,h,l,c,v -> with the edges of the noise area and the day's average price"""
    a=a.sort_values(['d','m']).copy(); q=a.groupby('d').agg(do=('o','first'),pc=('c','last')); q['pc']=q.pc.shift(1); a=a.merge(q,left_on='d',right_index=True)
    a['mv']=(a.c/a.do-1).abs(); z=a.pivot_table(index='d',columns='m',values='mv').rolling(n,min_periods=10).mean().shift(1).stack().rename('sig').reset_index(); a=a.merge(z,on=['d','m'],how='left').sort_values(['d','m'])
    a['up']=np.maximum(a.do,a.pc)*(1+a.sig); a['dn']=np.minimum(a.do,a.pc)*(1-a.sig); w=a.v.where(a.v>0,1.0) if 'v' in a else 1.0
    tp=(a.h+a.l+a.c)/3; a['vw']=(tp*w).groupby(a.d).cumsum()/(pd.Series(w,index=a.index)).groupby(a.d).cumsum(); return a
def play(a,open_m,last,cost,every=30,stop=True,first=30):
    out=[]
    for d,g in a.groupby('d',sort=True):
        if g.sig.isna().all(): continue
        m=g.m.values; c=g.c.values; o=g.o.values; up=g.up.values; dn=g.dn.values; vw=g.vw.values; pos=0; n=len(m); ent=0.; tin=0
        for i in range(n-1):
            k=m[i]+1-open_m
            if k<first or k%every or np.isnan(up[i]): continue
            if m[i]+1>=last: break
            want=1 if c[i]>up[i] else -1 if c[i]<dn[i] else 0
            if pos and ((stop and (pos>0 and c[i]<max(up[i],vw[i]) or pos<0 and c[i]>min(dn[i],vw[i]))) or (not stop and want==-pos)):
                out.append((d,pos,tin,m[i+1],pos*(o[i+1]/ent-1)-cost)); pos=0
            if not pos and want and (not stop or want*(c[i]-vw[i])>0): pos=want; ent=o[i+1]; tin=m[i+1]
        if pos:
            j=min(np.searchsorted(m,last),n-1); out.append((d,pos,tin,m[j],pos*(c[j]/ent-1)-cost))
    return pd.DataFrame(out,columns=['d','s','i','o','r'])
def tell(n,x,years=True):
    if not len(x): print(n,'no trades'); return
    g=x.groupby('d').r.sum()*1e4; t=g.mean()/g.std()*len(g)**.5; print(f"{n:34s} trades {len(x):5d} won {(x.r>0).mean():.0%} per trade {x.r.mean()*1e4:+5.1f} hundredths of a percent, t {t:+.1f}")
    if years: y=(x.d//10000); print('     by year:',' '.join(f'{k}:{v.r.mean()*1e4:+.0f}({len(v)})' for k,v in x.groupby(y)))
if __name__=='__main__':
    if LOCAL:
        H='/home/claude/work/hist/'; a=pd.read_parquet(H+'nf_clean.parquet'); f=pd.read_parquet(H+'fu_clean.parquet')[['d','m','v']]; a=a[['d','m','o','h','l','c']].merge(f,on=['d','m'],how='left').fillna({'v':0}); a=a[(a.m>=555)&(a.m<930)]; s=states(a)
        for st in(True,False): tell(f'NIFTY 2008-2023 stop={st}',play(s,555,915,.0002,stop=st))
        for e in (5,15): tell(f'NIFTY looked at every {e} min',play(s,555,915,.0002,every=e),False)
        P=[]
        for p in sorted(glob.glob(H+'st_*.parquet')):
            b=pd.read_parquet(p); x=pd.to_datetime(b.s+19800,unit='s'); b=pd.DataFrame(dict(d=x.dt.year*10000+x.dt.month*100+x.dt.day,m=x.dt.hour*60+x.dt.minute,o=b.open,h=b.high,l=b.low,c=b.close,v=b.volume)); b=b[(b.m>=555)&(b.m<930)]
            z=play(states(b),555,915,.0006); z['u']=p; P.append(z)
        P=pd.concat(P); tell('45 stocks 2017-2023',P); v=s.groupby('d').c.agg(lambda c:0).index
    else:
        import events; events.chain=lambda *a:None
        from exam import rd2; events.rd=rd2
        for u,g,om,last,cost in (('NIFTY','index',555,915,.0002),('BANKNIFTY','index',555,915,.0002),('SENSEX','index',555,915,.0002),('CRUDEOIL','mcx',540,1380,.0005),('NATURALGAS','mcx',540,1380,.0008),('GOLDM','mcx',540,1380,.0003),('SILVERM','mcx',540,1380,.0004),('BTC','crypto',0,1425,.0005),('ETH','crypto',0,1425,.0006)):
            d=events.frame(u,g)
            if d is None: print('no',u); continue
            sh=19800 if g!='crypto' else 0; t=d.index.values.astype('int64')+sh; x=pd.to_datetime(t,unit='s'); a=pd.DataFrame(dict(d=x.year*10000+x.month*100+x.day,m=x.hour*60+x.minute,o=d.o.values,h=d.h.values,l=d.l.values,c=d.c.values,v=np.nan_to_num(d.fv.values)))
            s=states(a); print('from',a.d.min(),'to',a.d.max()); 
            for st in(True,False): tell(f'{u} stop={st}',play(s,om,last,cost,stop=st))
        P=[]
        for p in sorted({os.path.basename(f)[2:-7] for h in('hist/','more/') for f in glob.glob(h+'S_*.csv.gz')}-{'NIFTY','BANKNIFTY','SENSEX','FINNIFTY','MIDCPNIFTY'}):
            d=events.frame(p,'stock')
            if d is None or len(d)<5000: continue
            x=pd.to_datetime(d.index.values.astype('int64')+19800,unit='s'); a=pd.DataFrame(dict(d=x.year*10000+x.month*100+x.day,m=x.hour*60+x.minute,o=d.o.values,h=d.h.values,l=d.l.values,c=d.c.values,v=np.nan_to_num(d.v.values))); z=play(states(a),555,915,.0006); z['u']=p; P.append(z)
        P=pd.concat(P); print(P.u.nunique(),'stocks',P.d.min(),P.d.max()); tell('stocks',P); tell('stocks calls',P[P.s>0],False); tell('stocks puts',P[P.s<0],False)
