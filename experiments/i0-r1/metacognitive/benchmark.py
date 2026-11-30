"""I0 R1.3 offline membership proxy, no native or learning authority."""
import bisect, hashlib, json, platform, random, statistics, sys, time
SIZES=(4096,65536)
HORIZONS=(1,32,1024,8192)
ARMS=("baseline_bisect","always_index","sham","adaptive")
def digest(x):
    return hashlib.sha256(json.dumps(x,separators=(",",":")).encode()).hexdigest()
def make(n,h,rng):
    start=rng.randrange(1000000); step=rng.randrange(2,20)
    values=list(range(start,start+n*step,step))
    queries=[rng.randrange(start-step,start+(n+1)*step) for _ in range(h)]
    expected=[start<=q<start+n*step and (q-start)%step==0 for q in queries]
    return values,queries,expected
def binary(values,queries):
    n=len(values)
    def has(q):
        i=bisect.bisect_left(values,q)
        return i<n and values[i]==q
    return [has(q) for q in queries]
def measure(a,v,q,expected,policy):
    w=time.perf_counter_ns(); c=time.process_time_ns()
    route=policy.get((len(v),len(q)),"baseline_bisect") if a=="adaptive" else ("baseline_bisect" if a=="sham" else a)
    if a=="sham": route={"baseline_bisect":"baseline_bisect"}[route]
    if route=="always_index":
        index=set(v); out=[x in index for x in q]
    else: out=binary(v,q)
    cpu=time.process_time_ns()-c; wall=time.perf_counter_ns()-w
    return dict(cpu_ns=cpu,wall_ns=wall,route=route,exact=out==expected,output_sha256=digest(out))
def row(n,h,i,rng,arms,policy):
    v,q,e=make(n,h,rng); order=list(arms); rng.shuffle(order)
    return dict(n=n,h=h,trial=i,order=order,input_sha256=digest([v,q]),oracle_sha256=digest(e),
                samples={a:measure(a,v,q,e,policy) for a in order})
def run():
    cal=[]; held=[]; policy={}; decisions=[]
    rng=random.Random(13001)
    cw=time.perf_counter_ns(); cc=time.process_time_ns()
    for n in SIZES:
        for h in HORIZONS:
            bc=time.process_time_ns()
            rows=[row(n,h,i,rng,ARMS[:3],{}) for i in range(12)]
            cal.extend(rows)
            pairs=[r["samples"] for r in rows]
            base=[s["baseline_bisect"]["cpu_ns"] for s in pairs]
            lower=min(s["baseline_bisect"]["cpu_ns"]-s["always_index"]["cpu_ns"] for s in pairs)
            overhead=max(0,max(s["sham"]["cpu_ns"]-s["baseline_bisect"]["cpu_ns"] for s in pairs))
            margin=max(5000,.1*statistics.median(base))
            cost=time.process_time_ns()-bc
            net=lower-overhead-cost/1000
            route="always_index" if net>margin and all(s["exact"] for p in pairs for s in p.values()) else "baseline_bisect"
            policy[n,h]=route
            decisions.append(dict(n=n,h=h,lower_saving_ns=lower,overhead_ns=overhead,calibration_cpu_ns=cost,projected_net_ns=net,margin_ns=margin,route=route))
    cal_cpu=time.process_time_ns()-cc; cal_wall=time.perf_counter_ns()-cw
    rng=random.Random(13002)
    for n in SIZES:
        for h in HORIZONS:
            for i in range(20): held.append(row(n,h,i,rng,ARMS,policy))
    def summary(rows):
        return {a:dict(cpu_ns=sum(r["samples"][a]["cpu_ns"] for r in rows),wall_ns=sum(r["samples"][a]["wall_ns"] for r in rows),exact=sum(r["samples"][a]["exact"] for r in rows)) for a in ARMS}
    totals=summary(held)
    return dict(scope="OFFLINE_PROXY_SINGLE_ENVIRONMENT",python=sys.version.split()[0],platform=platform.system()+" "+platform.machine(),
                calibration=cal,holdout=held,decisions=decisions,calibration_cpu_ns=cal_cpu,calibration_wall_ns=cal_wall,
                totals=totals,by_bucket=[dict(n=n,h=h,totals=summary([r for r in held if r["n"]==n and r["h"]==h])) for n in SIZES for h in HORIZONS],
                unique_input_hashes=len({r["input_sha256"] for r in cal+held}),learning_authority=False,dispatch_authority=False,thermal="UNKNOWN",energy="UNKNOWN")
if __name__=="__main__":
    print(json.dumps(run(),indent=2))
