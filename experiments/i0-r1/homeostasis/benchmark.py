"""R1.6 generic measured microprobe; offline proxy, no native authority."""
import bisect, hashlib, json, random, statistics, sys, time, platform
from pathlib import Path
N=4096; HS=(32,1024,8192); ARMS=('binary','index','r15_frozen','r16_generic'); REGS=('ordinary','wide_integer','late_collisions','global_collisions','repeated_queries','mixed_width')
EXPECTED='0b1ce331a3d23988bb20a6d689e3661c2f43c3f892620f1816e2a3061d553ad3'
def digest(x): return hashlib.sha256(json.dumps(x,separators=(',',':')).encode()).hexdigest()
def make(h,reg,rng):
    start=rng.randrange(1000000); step=rng.randrange(3,30); mod=sys.hash_info.modulus
    if reg=='wide_integer': v=[(1<<2048)+start+i*step for i in range(N)]
    elif reg=='mixed_width': v=[start+i*step for i in range(N//2)]+[(1<<1024)+start+i*step for i in range(N//2)]
    elif reg=='late_collisions': v=[start+i*step for i in range(3072)]+[start+(i+1)*mod for i in range(1024)]
    elif reg=='global_collisions': v=[start+i*mod for i in range(N)]
    else: v=[start+i*step for i in range(N)]
    if reg=='repeated_queries':
        pool=[(rng.randrange(N),rng.randrange(2)) for _ in range(8)]; draws=[rng.choice(pool) for _ in range(h)]
    else: draws=[(rng.randrange(N),rng.randrange(2)) for _ in range(h)]
    return v,[v[i]+off for i,off in draws],[off==0 for _,off in draws]
def binary(v,q):
    n=len(v)
    def has(x):
        i=bisect.bisect_left(v,x); return i<n and v[i]==x
    return [has(x) for x in q]
def indexed(v,q):
    s=set(v); out=[x in s for x in q]; del s; return out
def build(v,cap):
    c=time.process_time_ns(); s=set()
    for i in range(0,len(v),128):
        s.update(v[i:i+128]); count=min(i+128,len(v))
        if time.process_time_ns()-c>cap:
            del s; return None,count,time.process_time_ns()-c
    return s,len(v),time.process_time_ns()-c
def measure(a,v,q,e,rules):
    w=time.perf_counter_ns(); c=time.process_time_ns(); probe=0; build_ns=0; count=0; cap=None; abort=False; route='binary'; used=0
    h=len(q); r=rules[str(h)]
    if a=='index': route='index'; out=indexed(v,q)
    elif a=='binary' or r['lower_ns']<=5000: out=binary(v,q)
    elif a=='r15_frozen':
        p=time.process_time_ns(); flag=len({hash(v[i]) for i in range(0,N,N//32)})<24; probe=time.process_time_ns()-p
        if flag: route='hash_reject'; out=binary(v,q)
        else:
            cap=r['budget_ns']; s,count,build_ns=build(v,cap)
            if s is None: route='build_abort'; abort=True; out=binary(v,q)
            else: route='index'; out=[x in s for x in q]; del s
    else:
        p=time.process_time_ns(); out=binary(v,q[:64]); probe=time.process_time_ns()-p; used=64
        remaining=h-used; cap=max(1000,int(.5*probe*remaining/used)); s,count,build_ns=build(v,cap)
        if s is None: route='build_abort'; abort=True; out.extend(binary(v,q[used:]))
        else:
            p=time.process_time_ns(); sample=[x in s for x in q[used:used+64]]; ix=time.process_time_ns()-p; out.extend(sample); used+=len(sample)
            if ix/len(sample)<probe/64: route='index'; out.extend(x in s for x in q[used:]); del s
            else: route='query_fallback'; del s; out.extend(binary(v,q[used:]))
    cpu=time.process_time_ns()-c; wall=time.perf_counter_ns()-w
    return dict(cpu_ns=cpu,wall_ns=wall,route=route,probe_cpu_ns=probe,build_cpu_ns=build_ns,build_keys=count,budget_ns=cap,aborted=abort,reused_query_answers=used,exact=out==e,output_sha256=digest(out))
def summary(rows): return {a:dict(cpu_ns=sum(r['samples'][a]['cpu_ns'] for r in rows),wall_ns=sum(r['samples'][a]['wall_ns'] for r in rows),exact=sum(r['samples'][a]['exact'] for r in rows)) for a in ARMS}
def run(path):
    w=time.perf_counter_ns(); c=time.process_time_ns(); raw=Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=EXPECTED: raise ValueError('prior digest mismatch')
    prior=json.loads(raw); rules=prior['rules']; setup_cpu=time.process_time_ns()-c; setup_wall=time.perf_counter_ns()-w
    rng=random.Random(16006); rows=[]
    for reg in REGS:
        for h in HS:
            for i in range(8):
                v,q,e=make(h,reg,rng); order=list(ARMS); rng.shuffle(order)
                rows.append(dict(regime=reg,h=h,trial=i,order=order,input_sha256=digest([v,q]),oracle_sha256=digest(e),samples={a:measure(a,v,q,e,rules) for a in order}))
    totals=summary(rows); own=totals['r16_generic']['cpu_ns']; history=prior['calibration_cpu_ns']+484884750
    return dict(scope='OFFLINE_PROXY_SINGLE_ENVIRONMENT',python=sys.version.split()[0],platform=platform.system()+' '+platform.machine(),prior_sha256=EXPECTED,setup_cpu_ns=setup_cpu,setup_wall_ns=setup_wall,new_calibration_cpu_ns=0,historical_calibration_cpu_ns=history,rows=rows,totals=totals,by_regime={r:summary([x for x in rows if x['regime']==r]) for r in REGS},unique_inputs=len({r['input_sha256'] for r in rows}),exact=all(s['exact'] and s['output_sha256']==r['oracle_sha256'] for r in rows for s in r['samples'].values()),routes={a:{route:sum(r['samples'][a]['route']==route for r in rows) for route in ('binary','hash_reject','build_abort','index','query_fallback')} for a in ('r15_frozen','r16_generic')},probe_cpu_ns=sum(r['samples']['r16_generic']['probe_cpu_ns'] for r in rows),reused_query_answers=sum(r['samples']['r16_generic']['reused_query_answers'] for r in rows),aborts_by_regime={reg:sum(r['samples']['r16_generic']['aborted'] for r in rows if r['regime']==reg) for reg in REGS},cost_with_setup_ns=own+setup_cpu,cost_with_history_ns=own+setup_cpu+history,learning_authority=False,dispatch_authority=False,thermal='UNKNOWN',energy='UNKNOWN')
if __name__=='__main__': print(json.dumps(run(sys.argv[1]),indent=2))
