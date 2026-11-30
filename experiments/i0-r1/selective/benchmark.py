"""I0 R1.2: exact CNF counting, proxy routing only."""
import hashlib, itertools, json, random, statistics, time, platform, sys

BUCKETS=(8,20,40,80)
ARMS=("strong_bitmask","always_pruned","adaptive")

def make(n,rng):
    return [tuple((i,rng.randrange(2)) for i in rng.sample(range(12),3)) for _ in range(n)]

def strong(cs):
    masks=[(sum(1<<i for i,v in c),sum(1<<i for i,v in c if not v)) for c in cs]
    return sum(not any(x&m==b for m,b in masks) for x in range(4096))

def pruned(cs):
    def dfs(x):
        n=len(x)
        if any(all(i<n and x[i]!=v for i,v in c) for c in cs): return 0
        if n==12: return 1
        return dfs(x+(0,))+dfs(x+(1,))
    return dfs(())

def oracle(cs):
    return sum(all(any(x[i]==v for i,v in c) for c in cs) for x in itertools.product((0,1),repeat=12))

def digest(x):
    return hashlib.sha256(json.dumps(x,separators=(",",":")).encode()).hexdigest()

def measure(arm,cs,policy,expected):
    w0=time.perf_counter_ns()
    c0=time.process_time_ns()
    route=policy.get(len(cs),"strong_bitmask") if arm=="adaptive" else arm
    out=(pruned if route=="always_pruned" else strong)(cs)
    cpu=time.process_time_ns()-c0
    wall=time.perf_counter_ns()-w0
    return {"cpu_ns":cpu,"wall_ns":wall,"route":route,"output_sha256":digest(out),"exact":out==expected}

def run():
    calibration=[]; holdout=[]; policy={}
    rng=random.Random(12001)
    for n in BUCKETS:
        rows=[]
        for i in range(10):
            cs=make(n,rng); expected=oracle(cs)
            order=list(ARMS[:2]); rng.shuffle(order)
            m={a:measure(a,cs,{},expected) for a in order}
            row={"bucket":n,"trial":i,"input_sha256":digest(cs),"oracle_sha256":digest(expected),"order":order,"samples":m}
            rows.append(row); calibration.append(row)
        ratios=[r["samples"]["strong_bitmask"]["cpu_ns"]/max(1,r["samples"]["always_pruned"]["cpu_ns"]) for r in rows]
        policy[n]="always_pruned" if statistics.median(ratios)>=1.10 and sum(x>1 for x in ratios)>=8 and all(s["exact"] for r in rows for s in r["samples"].values()) else "strong_bitmask"
    frozen=dict(policy); rng=random.Random(12002)
    for n in BUCKETS:
        for i in range(20):
            cs=make(n,rng); expected=oracle(cs)
            order=list(ARMS); rng.shuffle(order)
            m={a:measure(a,cs,frozen,expected) for a in order}
            holdout.append({"bucket":n,"trial":i,"input_sha256":digest(cs),"oracle_sha256":digest(expected),"order":order,"samples":m})
    def summary(rows):
        return {a:{"cpu_ns":sum(r["samples"][a]["cpu_ns"] for r in rows),"wall_ns":sum(r["samples"][a]["wall_ns"] for r in rows),"exact":sum(r["samples"][a]["exact"] for r in rows)} for a in ARMS}
    cal_cpu=sum(s["cpu_ns"] for r in calibration for s in r["samples"].values())
    totals=summary(holdout); saving=totals["strong_bitmask"]["cpu_ns"]-totals["adaptive"]["cpu_ns"]
    return {"scope":"OFFLINE_PROXY_SINGLE_ENVIRONMENT","python":sys.version.split()[0],"platform":platform.system()+" "+platform.machine(),"policy":frozen,"calibration":calibration,"holdout":holdout,"by_bucket":{n:summary([r for r in holdout if r["bucket"]==n]) for n in BUCKETS},"totals":totals,"calibration_arm_cpu_ns":cal_cpu,"break_even_tasks_lower_bound":cal_cpu*len(holdout)/saving if saving>0 else None,"thermal":"UNKNOWN","energy":"UNKNOWN","learning_authority":False,"dispatch_authority":False}

if __name__=="__main__":
    print(json.dumps(run(),indent=2))
