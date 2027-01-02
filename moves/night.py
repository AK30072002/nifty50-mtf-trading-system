"""Holding over the night: the market has left its usual range at 3:10 PM. What happens until the next morning?"""
import numpy as np,pandas as pd
def nights(b,D):
    """b: 5-minute candles with out; result in hundredths of a percent in the direction"""
    g=b.groupby('d').indices; R=[]; ds=D.d.values
    for i in range(20,len(ds)-1):
        ix=g[ds[i]]; jx=g[ds[i+1]]; k=b.k.values[ix]; q=ix[np.searchsorted(k,70)] if k[-1]>=70 else None
        if q is None or len(jx)<15: continue
        e=b.c.values[q]; hi,lo=b.h.values[ix].max(),b.l.values[ix].min(); pos=(e-lo)/max(hi-lo,1e-9); w=int(b.out.values[q]); day=e/b.o.values[ix[0]]-1; C=b.c.values
        R.append((ds[i],w,pos,day,D.atr.values[i]/e*1e4,b.o.values[jx[0]]/e-1,C[jx[2]]/e-1,C[jx[11]]/e-1,C[jx[-1]]/e-1))
    return pd.DataFrame(R,columns='d w pos day atr open m15 h1 close'.split())
def show(t,N):
    for nm,x in (('up, out of range',N[N.w>0]),('up, out, near the high',N[(N.w>0)&(N.pos>.8)]),('down, out of range',N[N.w<0]),('down, out, near the low',N[(N.w<0)&(N.pos<.2)]),('all days as calls',N.assign(w=1))):
        if len(x)<20: print(t,nm,len(x)); continue
        print(t,nm,len(x),' '.join(f"{c}:{(x[c]*x.w).mean()*1e4:+.1f}(t{(x[c]*x.w).mean()/(x[c]*x.w).std()*len(x)**.5:+.1f})" for c in('open','m15','h1','close')),'won by 1h',f"{(x.h1*x.w>0).mean():.0%}",'day size',round(x.atr.mean()))
if __name__=='__main__':
    from lev import load,H; from gen import prep; from old_five import five
    b,D,T=prep(five(load(H+'nf_clean.parquet')),48,12); N=nights(b,D); show('NIFTY 2008-2023',N); show('NIFTY 2017-2023',N[N.d>20170101])
