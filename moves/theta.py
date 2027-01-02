"""Does the option formula in the old-price tests flatter the buyer? Real one-minute premiums of NIFTY options against the formula with the volatility of the moment of buying."""
import sys; sys.argv=['x','fresh']; sys.path.insert(0,'lg')
import events; events.chain=lambda *a:None
from exam import rd2
from base import *
import warnings; warnings.filterwarnings('ignore'); events.rd=rd2
from league.options import price, implied, YEAR
d=events.frame('NIFTY','index'); d=d[d.index>=T('2026-11-09')]; t=d.index.values.astype('int64'); c=d.c.values; D=(t+19800)//86400; mi=((t+19800)%86400)//60
def at(z,x,tol=180):
    ix=z.index.values; i=np.searchsorted(ix,x,side='right')-1; return None if i<0 or x-ix[i]>tol else float(z.c.iloc[i])
for end in('2027-01-05','2027-01-25'):
    O=opts('NIFTY',end); ks=sorted({k for k,_ in O}); E=T(end)+15.5*3600 if T(end)%86400 else T(end)+15.5*3600; out=[]
    for i in np.flatnonzero((mi%30==15)&(mi>=585)&(mi<=850)):
        j=np.searchsorted(t,t[i]+ (914-mi[i])*60); 
        if j>=len(t) or D[j]!=D[i]: continue
        for hold in (60,None):
            e=i+hold if hold else j
            if e>j: continue
            K=min(ks,key=lambda k:abs(k-c[i])); real=form=paid=0.; ok=True
            for y,call in(('CE',True),('PE',False)):
                z=O.get((K,y)); a=at(z,t[i]) if z is not None else None; b=at(z,t[e]) if z is not None else None
                if not a or not b: ok=False; break
                iv=implied(a,c[i],K,(E-t[i])/YEAR,call)
                if not iv: ok=False; break
                real+=b-a; form+=price(c[e],K,(E-t[e])/YEAR,iv,call)-a; paid+=a
            if ok: out.append((D[i],hold or 0,real,form,paid,(E-t[i])/86400,c[i],iv))
    X=pd.DataFrame(out,columns=['D','hold','real','form','paid','left','spot','iv'])
    for h,x in X.groupby('hold'):
        q=(x.real-x.form)/x.paid*100; g=q.groupby(x.D).mean(); print(end,'held','to 3:14 PM' if h==0 else '1 hour','n',len(x),'days',x.D.nunique(),'average days left',round(x.left.mean(),1),'call+put really changed',f'{(x.real/x.paid).mean()*100:+.2f}%','formula',f'{(x.form/x.paid).mean()*100:+.2f}%','difference',f'{q.mean():+.2f}% (±{2*g.std()/len(g)**.5:.2f}) of the premium','= points',round((x.real-x.form).mean(),1))
        for a,b in((0,8),(8,15),(15,40),(40,99)):
            z=x[(x.left>=a)&(x.left<b)]; 
            if len(z)>20: print('    days left',a,b,len(z),'difference points',round((z.real-z.form).mean(),1),'paid',round(z.paid.mean()))
# the signals of the new idea since 9 November, with real premiums
