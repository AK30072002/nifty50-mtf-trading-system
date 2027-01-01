"""All sudden starts: price runs at least 0.8 usual 5-minute candles in three minutes and leaves the range of the 15 minutes before. What was known then, what came after."""
from base import *
import warnings; warnings.filterwarnings("ignore")
import gzip, base64, io, json
from numpy.lib.stride_tricks import sliding_window_view as win
IDX=('NIFTY','BANKNIFTY','SENSEX'); 
def frame(u,g):
    if g=='crypto':
        d=rd(f'C_{u}',('t','o','h','l','c','v','buy','oi')); d=d.copy(); d['oi']=d.oi.ffill(); d['fv']=d.v; return d
    if g=='mcx':
        d=rd(f'F_{u}_0').copy(); d['fv']=d.v; d['buy']=np.nan; m=(d.index.values+19800)%86400//60; return d[(m>=540)&(m<1410)]
    s=rd(f'S_{u}'); 
    if s is None: return None
    d=s[['o','h','l','c','v']].copy(); f=glob.glob(H+f'F_{u}_0*.csv.gz'); F=rd(os.path.basename(f[0])[:-7]) if f else None
    if F is not None: d['fv']=F.v.reindex(d.index).fillna(0) if g=='index' else d.v; d['oi']=F.oi.reindex(d.index).ffill(limit=10); d['fc']=F.c.reindex(d.index).ffill(limit=5)
    else: d['fv']=np.nan; d['oi']=np.nan
    d['buy']=np.nan; m=(d.index.values+19800)%86400//60; return d[(m>=555)&(m<930)]
def chain(u,end,idx):
    """open puts and calls at the price and three strikes on both sides, minute by minute"""
    O=opts(u,end); ks=sorted({k for k,_ in O})
    if not O: return None
    return ks,{k:v.oi.reindex(idx).ffill() for k,v in O.items()}
def run(u,g,out):
    d=frame(u,g)
    if d is None or len(d)<3000: print('no',u); return
    t=d.index.values.astype('int64'); o,h,l,c=(d[x].values for x in 'ohlc'); fv=d.fv.values; oi=d.oi.values if 'oi' in d else np.full(len(d),np.nan); buy=d.buy.values
    sh=19800 if g!='crypto' else 0
    D=(t+sh)//86400; mi=((t+19800)%86400)//60
    start={'index':555,'stock':555,'mcx':540,'crypto':0}[g]
    # 5-minute candles
    b=(t+sh-(start*60 if g!='crypto' else 0))//300
    cut=np.r_[0,np.flatnonzero(np.diff(b))+1]; end=np.r_[cut[1:],len(t)]
    O5,H5,L5,C5=o[cut],np.maximum.reduceat(h,cut),np.minimum.reduceat(l,cut),c[end-1]; T5=t[cut]; D5=D[cut]
    pc=np.r_[C5[0],C5[:-1]]; same=np.r_[False,D5[1:]==D5[:-1]] if g!='crypto' else np.ones(len(C5),bool)
    tr=np.where(same,np.maximum(H5,pc)-np.minimum(L5,pc),H5-L5); atr=pd.Series(tr).ewm(alpha=1/14,adjust=False).mean().values
    e9=pd.Series(C5).ewm(span=27,adjust=False).mean().values; e21=pd.Series(C5).ewm(span=63,adjust=False).mean().values      # like 9 and 21 on 15 minutes
    five=np.searchsorted(cut,np.arange(len(t)),side='right')-1          # the candle that is forming
    a5=atr[np.maximum(five-1,0)]
    # the day's average price, usual volume of the minute of the day
    pv=pd.DataFrame(dict(D=D,x=(h+l+c)/3*np.nan_to_num(fv,nan=1)+0,w=np.nan_to_num(fv,nan=1)+1e-9)); pv['x']=(h+l+c)/3*pv.w; q=pv.groupby('D').cumsum(); vw=(q.x/q.w).values
    u5=pd.DataFrame(dict(D=D,q=mi//15,v=fv)).groupby(['D','q']).v.mean().unstack(); us=u5.rolling(10,min_periods=3).mean().shift(1)
    useful=pd.Series(us.stack() if us.notna().any().any() else {},dtype=float)
    dayopen=pd.Series(o).groupby(D).transform('first').values
    n=len(t); r3=np.zeros(n); r3[3:]=c[3:]-c[:-3]
    ok=np.zeros(n,bool); ok[20:]=(t[20:]-t[:-20]<=20*60+ (0 if g!='stock' else 300))
    hi=pd.Series(h).rolling(15).max().shift(3).values; lo=pd.Series(l).rolling(15).min().shift(3).values
    hi60=pd.Series(h).rolling(60,min_periods=20).max().shift(3).values; lo60=pd.Series(l).rolling(60,min_periods=20).min().shift(3).values
    up=ok&(r3>=.8*a5)&(c>hi); dn=ok&(r3<=-.8*a5)&(c<lo)
    w0,w1={'index':(570,880),'stock':(570,880),'mcx':(560,1340),'crypto':(0,1440)}[g]
    idx=np.flatnonzero((up|dn)&(mi>=w0)&(mi<=w1)); last={1:-1e9,-1:-1e9}
    CH=None
    if u in ('NIFTY','BANKNIFTY'):
        CH=chain(u,'2027-01-25',d.index); ch5=chain(u,'2027-01-05',d.index) if u=='NIFTY' else None
    for i in idx:
        s=1 if up[i] else -1
        if i<60 or t[i]-last[s]<15*60 or i+2>=n or D[i+1]!=D[i]: continue
        last[s]=t[i]; A=a5[i]; e=o[i+1]
        if not A>0: continue
        # what came after, in usual 5-minute candles
        j=i+1; k=min(n,i+1+120); k=j+np.searchsorted(D[j:k],D[i],side='right') if g!='crypto' else k
        fav=s*((h[j:k] if s>0 else l[j:k])-e)/A; adv=s*((l[j:k] if s>0 else h[j:k])-e)/A; cl=s*(c[j:k]-e)/A
        f=lambda m: (fav[:m].max(),adv[:m].min(),cl[min(m,len(cl))-1])
        # gaps between three candles of 5 minutes, left open, of the last 150 candles
        z=five[i]; gz=gs=0; near=99.
        for x in range(max(1,z-150),z-1):
            gu,gd=L5[x+1]-H5[x-1],L5[x-1]-H5[x+1]
            if s>0 and gu>.15*A: zl,zh=H5[x-1],L5[x+1]; P=1
            elif s<0 and gd>.15*A: zl,zh=H5[x+1],L5[x-1]; P=1
            elif s>0 and gd>.15*A: zl,zh=H5[x+1],L5[x-1]; P=-1
            elif s<0 and gu>.15*A: zl,zh=H5[x-1],L5[x+1]; P=-1
            else: continue
            later=slice(x+2,z)
            if P>0:          # a gap left in our direction: still open unless a candle closed beyond its far side; did price just touch it?
                if z>x+2 and ((C5[later]<zl).any() if s>0 else (C5[later]>zh).any()): continue
                lw=slice(max(0,i-15),i+1); ext=l[lw].min() if s>0 else h[lw].max()
                if zl-.1*A<=ext<=zh+.1*A: gz=1
            else:            # a gap left against us in front of the price
                if z>x+2 and ((C5[later]>zh).any() if s>0 else (C5[later]<zl).any()): continue
                dist=(zl-c[i])/A if s>0 else (c[i]-zh)/A
                if dist>-.3: near=min(near,max(dist,0))
        burstgap=(l[i]-h[i-2])*s if s>0 else (l[i-2]-h[i])
        v3=np.nanmean(fv[i-2:i+1]); base=useful.get((D[i],mi[i]//15),np.nan); v30=np.nanmean(fv[i-32:i-2])
        oc=lambda m: (oi[i]/oi[i-m]-1)*100 if oi[i-m]>0 else np.nan
        gr=np.abs(np.diff(c[i-5:i+1])).sum(); R30=(h[i-32:i-2].max()-l[i-32:i-2].min())/A
        row=dict(u=u,g=g,t=int(t[i]),s=s,A=A,p=c[i],r3=s*r3[i]/A,r1=s*(c[i]-c[i-1])/A,eff=abs(c[i]-c[i-5])/gr if gr else 0,R30=R30,b60=int(c[i]>hi60[i] if s>0 else c[i]<lo60[i]),vw=s*(c[i]-vw[i])/A,tr=s*int(np.sign(e9[z-1]-e21[z-1])),dayd=s*(c[i]-dayopen[i])/A,
            gz=gz,near=near,bg=burstgap/A,v3=v3/base if base and base>0 else np.nan,v30=v3/v30 if v30 and v30>0 else np.nan,o5=oc(5),o15=oc(15),buy=s*(2*np.nansum(buy[i-2:i+1])/max(np.nansum(fv[i-2:i+1]),1e-9)-1) if g=='crypto' else np.nan)
        for nm,C_ in (('m',CH),('w',ch5 if u=='NIFTY' else None)):
            if not C_: continue
            ks,OI=C_; kk=sorted(ks,key=lambda k:abs(k-c[i]))[:7]
            tot=sum(OI[k,y].iat[i] for k in kk for y in('CE','PE') if (k,y) in OI)
            if not tot>0: continue
            for m in (3,5,10,15):
                dc=sum(OI[k,'CE'].iat[i]-OI[k,'CE'].iat[i-m] for k in kk if (k,'CE') in OI); dp=sum(OI[k,'PE'].iat[i]-OI[k,'PE'].iat[i-m] for k in kk if (k,'PE') in OI)
                row[f'{nm}c{m}']=100*dc/tot; row[f'{nm}p{m}']=100*dp/tot
        for m in (10,20,30,60,120): row[f'f{m}'],row[f'a{m}'],row[f'c{m}']=f(m)
        out.append(row)
if __name__=='__main__':
    out=[]; T0=time.time()
    S=sorted({os.path.basename(f)[2:-7] for f in glob.glob(H+'S_*.csv.gz')}-{'NIFTY','BANKNIFTY','SENSEX','FINNIFTY','MIDCPNIFTY'})
    for u,g in [('NIFTY','index'),('BANKNIFTY','index'),('SENSEX','index')]+[(x,'stock') for x in S]+[(x,'mcx') for x in ('CRUDEOIL','NATURALGAS','GOLDM','SILVERM')]+[('BTC','crypto'),('ETH','crypto')]:
        a=len(out); run(u,g,out); print(u,len(out)-a,round(time.time()-T0),flush=True)
    E=pd.DataFrame(out).round(4); E.to_csv('hist/events.csv',index=False)
    z=base64.b64encode(gzip.compress(E.to_csv(index=False).encode(),9)).decode(); print('size',len(z)); print('B64BEGIN')
    for i in range(0,len(z),8000): print(z[i:i+8000])
    print('B64END')
