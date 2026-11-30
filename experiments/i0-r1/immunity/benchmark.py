"""I0 R1.5: offline proxy. No native model or training authority."""
import bisect, hashlib, json, random, statistics, sys, time, platform
from pathlib import Path
N=4096; HS=(32,1024,8192); ARMS=('binary','index','frozen_reuse','immune'); REGIMES=('normal','hidden_hash_collisions')
EXPECTED='4710696b1ccb78863bb6e4fe28bd226dd785619e0c812ca76921c451da904ec6'
def digest(x): return hashlib.sha256(json.dumps(x,separators=(',',':')).encode()).hexdigest()
def make(h,reg,rng):
    start=rng.randrange(1000000); step=rng.randrange(3,30)
    if reg=='normal': v=[start+i*step for i in range(N)]
    else: v=[start+i*sys.hash_info.modulus+(i%8)*2 for i in range(N)]
    # Each negative is key+1, strictly between adjacent keys, or above the last.
    draws=[(rng.randrange(N),rng.randrange(2)) for _ in range(h)]
    return v,[v[i]+off for i,off in draws],[off==0 for _,off in draws]
def binary(v,q):
    n=len(v)
    def has(x):
        i=bisect.bisect_left(v,x); return i<n and v[i]==x
    return [has(x) for x in q]
def indexed(v,q):
    s=set(v); out=[x in s for x in q]; del s; return out
def bounded(v,q,cap):
    c=time.process_time_ns(); s=set(); count=0
    for i in range(0,len(v),128):
        s.update(v[i:i+128]); count=min(i+128,len(v))
        if time.process_time_ns()-c>cap:
            del s; return binary(v,q),count,True
    out=[x in s for x in q]; del s; return out,count,False
def measure(a,v,q,e,rules,prior):
    w=time.perf_counter_ns(); c=time.process_time_ns(); probe=0; count=0; abort=False; flag=False
    h=len(q); route='binary'
    if a=='index': route='index'
    elif a=='frozen_reuse': route='index' if prior[h] else 'binary'
    elif a=='immune' and rules[h]['lower_ns']>5000:
        p=time.process_time_ns(); flag=len({hash(v[i]) for i in range(0,N,N//32)})<24; probe=time.process_time_ns()-p
        if not flag: route='bounded'
    if route=='index': out=indexed(v,q)
    elif route=='bounded': out,count,abort=bounded(v,q,rules[h]['budget_ns'])
    else: out=binary(v,q)
    cpu=time.process_time_ns()-c; wall=time.perf_counter_ns()-w
    return dict(cpu_ns=cpu,wall_ns=wall,route=route,probe_cpu_ns=probe,drift_flag=flag,build_keys=count,aborted=abort,exact=out==e,output_sha256=digest(out))
def row(h,reg,i,rng,arms,rules,prior):
    v,q,e=make(h,reg,rng); order=list(arms); rng.shuffle(order)
    return dict(h=h,regime=reg,trial=i,order=order,input_sha256=digest([v,q]),oracle_sha256=digest(e),samples={a:measure(a,v,q,e,rules,prior) for a in order})
def gain(r): return r['samples']['binary']['cpu_ns']-r['samples']['index']['cpu_ns']
def summarize(rr):
    return {a:{'cpu_ns':sum(r['samples'][a]['cpu_ns'] for r in rr),'wall_ns':sum(r['samples'][a]['wall_ns'] for r in rr),'exact':sum(r['samples'][a]['exact'] for r in rr)} for a in ARMS}
def run(path):
    w=time.perf_counter_ns(); c=time.process_time_ns(); raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=EXPECTED: raise ValueError('prior digest mismatch')
    p=json.loads(raw); prior={r['h']:r['prior']=='always_index' for r in p['rules'] if r['n']==N and r['h'] in HS}
    assert set(prior)==set(HS)
    setup_cpu=time.process_time_ns()-c; setup_wall=time.perf_counter_ns()-w
    w=time.perf_counter_ns(); c=time.process_time_ns(); train=[]; cal=[]; rules={}; rng=random.Random(15001)
    for h in HS: train.extend(row(h,'normal',i,rng,ARMS[:2],{},prior) for i in range(12))
    rng=random.Random(15002)
    for h in HS:
        tr=[r for r in train if r['h']==h]; pred=statistics.median(map(gain,tr)); budget=int(.5*statistics.median(r['samples']['binary']['cpu_ns'] for r in tr))
        rr=[row(h,'normal',i,rng,ARMS[:2],{},prior) for i in range(20)]; cal.extend(rr)
        lower=pred+sorted(gain(r)-pred for r in rr)[1]
        rules[h]=dict(pred_ns=pred,lower_ns=lower,budget_ns=budget)
    cal_cpu=time.process_time_ns()-c; cal_wall=time.perf_counter_ns()-w
    rng=random.Random(15003); held=[]
    for reg in REGIMES:
        for h in HS: held.extend(row(h,reg,i,rng,ARMS,rules,prior) for i in range(12))
    forced=[]
    for h in HS:
        v,q,e=make(h,'normal',rng); out,n,aborted=bounded(v,q,0)
        forced.append(dict(h=h,keys=n,aborted=aborted,exact=out==e,output_sha256=digest(out),oracle_sha256=digest(e)))
    coverage={reg:dict(covered=sum(gain(r)>=rules[r['h']]['lower_ns'] for r in held if r['regime']==reg),total=sum(r['regime']==reg for r in held)) for reg in REGIMES}
    probes=[r for r in held if r['samples']['immune']['probe_cpu_ns']>0]
    abstain=[r for r in held if r['samples']['immune']['route']=='binary' or r['samples']['immune']['aborted']]
    allrows=train+cal+held
    return dict(scope='OFFLINE_PROXY_SINGLE_ENVIRONMENT',python=sys.version.split()[0],platform=platform.system()+' '+platform.machine(),prior_sha256=EXPECTED,prior=prior,rules=rules,setup_cpu_ns=setup_cpu,setup_wall_ns=setup_wall,calibration_cpu_ns=cal_cpu,calibration_wall_ns=cal_wall,train=train,calibration=cal,holdout=held,forced=forced,totals=summarize(held),by_regime={reg:summarize([r for r in held if r['regime']==reg]) for reg in REGIMES},coverage=coverage,probe_count=len(probes),probe_cpu_ns=sum(r['samples']['immune']['probe_cpu_ns'] for r in probes),drift_counts={reg:dict(probed=sum(r['regime']==reg for r in probes),flagged=sum(r['regime']==reg and r['samples']['immune']['drift_flag'] for r in probes)) for reg in REGIMES},abstentions=len(abstain),missed_index_wins=sum(gain(r)>0 for r in abstain),aborts=sum(r['samples']['immune']['aborted'] for r in held),unique_inputs=len({r['input_sha256'] for r in allrows}),all_exact=all(s['exact'] and s['output_sha256']==r['oracle_sha256'] for r in allrows for s in r['samples'].values()),learning_authority=False,dispatch_authority=False,thermal='UNKNOWN',energy='UNKNOWN')
if __name__=='__main__': print(json.dumps(run(sys.argv[1]),indent=2))
