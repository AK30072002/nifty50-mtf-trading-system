import pandas as pd, numpy as np, glob, os, re, sys, time
pd.set_option('display.width',250); pd.set_option('display.max_columns',40); pd.set_option('display.max_rows',300)
H='hist/'
_c={}
def rd(n,cols=('t','o','h','l','c','v','oi')):
    if n in _c: return _c[n]
    try: d=pd.read_csv(H+n+'.csv.gz',header=None)
    except Exception: return None
    d.columns=list(cols)[:d.shape[1]]; d=d.drop_duplicates('t').set_index('t').sort_index().astype(float); _c[n]=d; return d
def day(t): return pd.to_datetime(np.asarray(t,dtype='int64')+19800,unit='s')
def opts(u,end):
    out={}
    for f in sorted(glob.glob(H+f'O_{u}_{end}_*.csv.gz')):
        m=re.search(r'_(\d+(?:\.\d+)?)_(CE|PE)\.csv',f); d=rd(os.path.basename(f)[:-7])
        if d is not None and len(d): out[float(m[1]),m[2]]=d
    return out
def T(s): return int(pd.Timestamp(s).timestamp())-19800
