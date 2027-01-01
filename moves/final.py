"""The final rule by period and day, which wall counts, and the marked days of NIFTY trade by trade."""
import exam2; from exam2 import *
src=open('exam2.py').read(); body=src[src.index("if __name__=='__main__':"):]; cut=body.index("    G={'NIFTY+BN'"); exec(compile('if True:\n'+body[:cut].split('\n',1)[1],'x','exec'))
L='lock +1 1/3, no target|r'; B='wait for 2 stops|r'; tre=(R.tr==1)&(R.vw>0); free=R.near>1; core=tre&free; wa=~(R.wa<=3); fa=~(R.fa<=3)
def cl(x,y):
    x=x[x[y].notna()]; n=len(x)
    if n<8: return f'n{n}'
    m=x[y].mean(); q=(x[y]-m).groupby(x.d).sum(); return f'{m:+.3f} ±{(q**2).sum()**.5/n:.3f} n{n} won {(x[y]>0).mean():.0%} days ahead {(x.groupby("d")[y].sum()>0).mean():.0%} of {x.d.nunique()}'
print('\n\nclustered by day'); 
for n,q in (('core: trend, no gap zone ahead',core),('core, no most-open strike within 3',core&wa),('core, no most-added strike within 3',core&fa),('core, neither (final rule)',core&wa&fa),('left out because of a wall',core&~(wa&fa))): print(f'{n:40s} lock: {cl(R[q],L)} | wait: {cl(R[q],B)}')
fin=core&wa&fa; R['per']=np.where(R.d<='2026-12-04','9 Nov-4 Dec',np.where(R.d<'2026-12-29','5-28 Dec','29 Dec-1 Jan'))
for p,x in R[fin].groupby('per'): print('final',p,cl(x,L))
for g,x in R[fin].groupby(np.where(R[fin].g=='index',R[fin].u,R[fin].g)): print('final',g,cl(x,L),'| wait',cl(x,B))
for s,x in R[fin].groupby('s'): print('final side',s,cl(x,L))
for h,x in R[fin&(R.g!='crypto')].groupby(pd.cut(((R.t+19800)%86400//60)[fin&(R.g!='crypto')],[0,615,675,795,880,1440])): print('final time',h,cl(x,L))
print('best ten and worst ten share:',R[fin][L].nlargest(20).sum().round(1),R[fin][L].sum().round(1),len(R[fin]))
Z=R[(R.u=='NIFTY')&(R.d>='2026-12-29')].sort_values('t'); print('\nNIFTY on the marked days')
for r in Z.itertuples():
    i=r.Index; print(day([r.t])[0].strftime('%d %b %H:%M'),'up  ' if r.s>0 else 'down',f'{r.p:.0f} start {r.r3:.1f} trend {r.tr} avg {r.vw:+.1f} zone ahead {min(r.near,99):.1f} wall {r.wa:.1f} added {r.fa:.1f} -> after 30 min best {r.f30:+.1f} worst {r.a30:+.1f}','| FINAL' if fin[i] else '|',f'lock {R.at[i,L]:+.2f} wait {R.at[i,B]:+.2f}')
print('\n\n@F all starts'); 
for g,x in [('ALL',R)]+list(R.groupby(np.where(R.g=='index',R.u,R.g))): print('@F',g,'| wait',cl(x,B),'| lock',cl(x,L))
for g,x in [('ALL',R[fin])]+list(R[fin].groupby(np.where(R[fin].g=='index',R[fin].u,R[fin].g))): print('@F final',g,'| wait',cl(x,B),'| lock',cl(x,L))
for n,q in (('trend, no zone',core),('zone within 1',(~free)),('OI agrees',fin&((R.s*(R.p10_-R.c10_))>0)),('OI does not agree',fin&((R.s*(R.p10_-R.c10_))<=0))): print('@F',n,'| lock',cl(R[q],L))
