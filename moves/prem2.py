import sys; from prem import *
COST=.012   # both sides and fees, share of the premium paid
def rules(C,P,g,prevC,prevP):
    """yields name, side, minute index, entry, level"""
    c={True:C,False:P}; spot=g.c.values; m=g.m.values; out=[]
    # 1 premium range (optionmentortamil): level of the call = (yesterday's low of the call + yesterday's high of the put)/2 and the other way round
    if prevC is not None:
        lev={True:(prevC['l'].min()+prevP['h'].max())/2,False:(prevP['l'].min()+prevC['h'].max())/2}
        for s in(True,False):
            a,b=c[s],c[not s]; ok=((spot>g.o.values[0]) if s else (spot<g.o.values[0]))&(a['c']>a['o'][0])&(b['c']<b['o'][0])&(b['c']<lev[not s])&(a['c']>lev[s]); i=np.flatnonzero(ok&(m<870))
            if len(i): out.append(('premium range',s,i[0],lev[s]))
    # 2 equilibrium line (strikepulse): middle of the highest high and the lowest low of call and put in the first five minutes
    f=m<560
    if not f.any(): return out
    L=(max(C['h'][f].max(),P['h'][f].max())+min(C['l'][f].min(),P['l'][f].min()))/2
    for s in(True,False):
        a=c[s]; i=np.flatnonzero((m%5==4)&(m>559)&(m<870)&(a['c']>L))
        if len(i): out.append(('line of balance',s,i[0],L))
    return out
def main(a,clock,wd,label):
    R=[]; bk=book(a,clock,wd); 
    for (d0,g0,l0),(d,g,left) in zip(bk,bk[1:]):
        step=50 if g.c.iloc[0]>3000 else 50; gap=(pd.Timestamp(str(d))-pd.Timestamp(str(d0))).days
        for name in('premium range','line of balance'):
            k=round((g0.c.iloc[-1] if name=='premium range' else g.c.values[min(4,len(g)-1)])/step)*step
            C=candles(g,k,left,clock); pc=pp=None
            if name=='premium range': q=candles(g0,k,left+gap,clock); pc,pp=q[True],q[False]
            for nm,s,i,L in rules(C[True],C[False],g,pc,pp):
                if nm!=name or i+1>=len(g): continue
                z=C[s]; e=z['o'][i+1]; u=.13*e   # 25 points of a 190 rupee premium
                for ex,st,tg in(('+25 points, stop 25 points',e-u,e+u),('+25 points, no stop',None,e+u),('stop below the line, to the close',min(L,e)-.25*u,None)):
                    r,j=walk(z,i,e,st,tg,g.m.values,COST*e); R.append((d,nm,ex,s,r/u,r/e))
    R=pd.DataFrame(R,columns=['d','n','x','s','r','pc'])
    for (n,x),z in R.groupby(['n','x']):
        u=z.groupby('d').r.sum(); print(f"{label} {clock:7s} {n}, {x}: {len(z)} trades, won {(z.r>0).mean():.0%}, {z.r.mean()*25:+.1f} points of 25 (±{2*z.r.std()/len(z)**.5*25:.1f}), by year "+' '.join(f"{y%100}:{v*25:+.0f}" for y,v in z.groupby(z.d//10000).r.mean().items()))
if __name__=='__main__':
    a=days()
    for clock in('even','session'): main(a,clock,3,'2010-2023')
