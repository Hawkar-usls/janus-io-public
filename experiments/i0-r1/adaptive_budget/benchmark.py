"""R1.4 offline proxy; no learning, native model, or network."""
import bisect, hashlib, json, random, statistics, time, sys, platform
from pathlib import Path
EXPECTED='1cf85c8f0a6ecabe1a987a00e31a8b82ee4a5873584b4883b8ea9ae9c6c08083'
ARMS=('strong_static','always_index','frozen_reuse','budget_guard')
SIZES=(4096,65536); HS=(1,32,1024,8192)
REGIMES=('stable_generic','certified_progression','declared_shift','unseen_horizon_256')
def digest(x): return hashlib.sha256(json.dumps(x,separators=(',',':')).encode()).hexdigest()
def load(path):
    raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=EXPECTED: raise ValueError('prior digest mismatch')
    p=json.loads(raw); rules={}
    for d in p['decisions']:
        k=(d['n'],d['h']); c=[r['samples'] for r in p['calibration'] if (r['n'],r['h'])==k]; h=[r['samples'] for r in p['holdout'] if (r['n'],r['h'])==k]
        gain=lambda s:s['baseline_bisect']['cpu_ns']-s['always_index']['cpu_ns']
        pred=statistics.median(map(gain,c)); residual=sorted(gain(s)-pred for s in h)[1]
        overhead=max(0,max(s['sham']['cpu_ns']-s['baseline_bisect']['cpu_ns'] for s in c))
        margin=max(5000,.1*statistics.median(s['baseline_bisect']['cpu_ns'] for s in c))
        lower=pred+residual
        rules[k]={'prior':d['route'],'prediction_ns':pred,'lower_ns':lower,'overhead_ns':overhead,'margin_ns':margin,'opt':d['route']=='always_index' and lower-overhead>margin}
    return p,rules

def make(n,h,reg,rng):
    start=rng.randrange(1000000); step=rng.randrange(2,20)
    if reg=='declared_shift': v=sorted(rng.sample(range(start,start+n*30),n))
    else: v=list(range(start,start+n*step,step))
    q=[rng.randrange(v[0]-step,v[-1]+step+1) for _ in range(h)]
    meta=(start,step,n) if reg=='certified_progression' else None
    return v,q,meta

def binary(v,q):
    n=len(v)
    def has(x):
        i=bisect.bisect_left(v,x); return i<n and v[i]==x
    return [has(x) for x in q]
def indexed(v,q):
    s=set(v); return [x in s for x in q]
def arithmetic(meta,q):
    start,step,n=meta; end=start+n*step
    return [start<=x<end and (x-start)%step==0 for x in q]
def measure(a,v,q,meta,reg,rules,expected):
    w=time.perf_counter_ns(); c=time.process_time_ns()
    k=(len(v),len(q))
    if a=='strong_static': route='arithmetic' if meta is not None else 'bisect'
    elif a=='always_index': route='index'
    elif a=='frozen_reuse': route='index' if rules.get(k,{}).get('prior')=='always_index' else 'bisect'
    else:
        if meta is not None: route='arithmetic'
        elif reg=='declared_shift' or k not in rules: route='bisect'
        else: route='index' if rules[k]['opt'] else 'bisect'
    out=arithmetic(meta,q) if route=='arithmetic' else indexed(v,q) if route=='index' else binary(v,q)
    cpu=time.process_time_ns()-c; wall=time.perf_counter_ns()-w
    return dict(cpu_ns=cpu,wall_ns=wall,route=route,exact=out==expected,output_sha256=digest(out))
def run(path):
    w=time.perf_counter_ns(); c=time.process_time_ns(); p,rules=load(path)
    setup_cpu=time.process_time_ns()-c; setup_wall=time.perf_counter_ns()-w
    rng=random.Random(14004); rows=[]
    for reg in REGIMES:
        for n in SIZES:
            for h in ((256,) if reg=='unseen_horizon_256' else HS):
                for i in range(8):
                    v,q,meta=make(n,h,reg,rng); expected=binary(v,q); order=list(ARMS); rng.shuffle(order)
                    rows.append(dict(regime=reg,n=n,h=h,trial=i,input_sha256=digest([v,q,meta]),oracle_sha256=digest(expected),order=order,samples={a:measure(a,v,q,meta,reg,rules,expected) for a in order}))
    def summary(rr):
        return {a:dict(cpu_ns=sum(r['samples'][a]['cpu_ns'] for r in rr),wall_ns=sum(r['samples'][a]['wall_ns'] for r in rr),exact=sum(r['samples'][a]['exact'] for r in rr)) for a in ARMS}
    stable=[r for r in rows if r['regime']=='stable_generic']; covered=[]
    for r in stable:
        s=r['samples']; covered.append(s['strong_static']['cpu_ns']-s['always_index']['cpu_ns']>=rules[r['n'],r['h']]['lower_ns'])
    return dict(scope='OFFLINE_PROXY_SINGLE_ENVIRONMENT',python=sys.version.split()[0],platform=platform.system()+' '+platform.machine(),prior_sha256=EXPECTED,setup_cpu_ns=setup_cpu,setup_wall_ns=setup_wall,historical_calibration_cpu_ns=p['calibration_cpu_ns'],rules=[dict(n=k[0],h=k[1],**v) for k,v in rules.items()],rows=rows,totals=summary(rows),by_regime={reg:summary([r for r in rows if r['regime']==reg]) for reg in REGIMES},stable_coverage=dict(covered=sum(covered),total=len(covered)),guard_routes={route:sum(r['samples']['budget_guard']['route']==route for r in rows) for route in ('arithmetic','bisect','index')},unique_inputs=len({r['input_sha256'] for r in rows}),learning_authority=False,dispatch_authority=False,thermal='UNKNOWN',energy='UNKNOWN')
if __name__=='__main__': print(json.dumps(run(sys.argv[1]),indent=2))
