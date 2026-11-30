"""I0 R1.1: offline proxy, no native JANUS, no training or network."""
import itertools, math, random, time, json, hashlib, platform, sys, statistics

ARMS = ("baseline", "sham", "optimized")
DOMAINS = ("math", "logic", "neural")

def gcd_scan(a,b):
    for d in range(min(a,b),0,-1):
        if a%d==0 and b%d==0: return d

def gcd_euclid(a,b):
    while b: a,b=b,a%b
    return a

def make(domain,rng):
    if domain=="math":
        return [(rng.randrange(500,3500),rng.randrange(500,3500)) for _ in range(64)]
    if domain=="logic":
        return [tuple((i,rng.randrange(2)) for i in rng.sample(range(12),3)) for _ in range(30)]
    return ([[rng.randrange(-4,5) if rng.random()<.15 else 0 for _ in range(32)] for _ in range(24)],
            [[rng.randrange(-4,5) if rng.random()<.15 else 0 for _ in range(24)] for _ in range(12)],
            [[rng.randrange(-5,6) for _ in range(32)] for _ in range(32)])

def exhaustive(cs):
    return sum(all(any(x[i]==v for i,v in c) for c in cs) for x in itertools.product((0,1),repeat=12))

def pruned(cs):
    def dfs(x):
        n=len(x)
        if any(all(i<n and x[i]!=v for i,v in c) for c in cs): return 0
        if n==12: return 1
        return dfs(x+(0,))+dfs(x+(1,))
    return dfs(())

def dense(w,x):
    return [sum(a*b for a,b in zip(row,x)) for row in w]

def sparse(w):
    return [[(i,a) for i,a in enumerate(row) if a] for row in w]

def sparse_apply(w,x):
    return [sum(a*x[i] for i,a in row) for row in w]

def solve(domain,data,arm):
    if arm=="sham":
        # Inert dispatch, same algorithm as baseline.
        arm={"sham":"baseline"}[arm]
    if domain=="math":
        return [(gcd_euclid if arm=="optimized" else gcd_scan)(a,b) for a,b in data]
    if domain=="logic":
        return (pruned if arm=="optimized" else exhaustive)(data)
    w1,w2,xs=data
    if arm=="optimized":
        p,q=sparse(w1),sparse(w2)
        return [sparse_apply(q,[max(0,z) for z in sparse_apply(p,x)]) for x in xs]
    return [dense(w2,[max(0,z) for z in dense(w1,x)]) for x in xs]

def oracle(domain,data):
    if domain=="math": return [math.gcd(a,b) for a,b in data]
    if domain=="logic":
        masks=[sum(1<<i for i,v in c) for c in data]
        bad=[sum(1<<i for i,v in c if not v) for c in data]
        return sum(not any((x&m)==b for m,b in zip(masks,bad)) for x in range(4096))
    w1,w2,xs=data
    out=[]
    for x in xs:
        h=[max(0,sum(w1[j][i]*x[i] for i in range(32))) for j in range(24)]
        out.append([sum(w2[j][i]*h[i] for i in range(24)) for j in range(12)])
    return out

def digest(x):
    return hashlib.sha256(json.dumps(x,separators=(",",":")).encode()).hexdigest()

def run():
    rng=random.Random(1101)
    rows={}
    for d in DOMAINS:
        rows[d]=[]
        for trial in range(30):
            data=make(d,rng)
            expected=oracle(d,data)
            order=list(ARMS)
            rng.shuffle(order)
            samples={}
            for a in order:
                w0=time.perf_counter_ns()
                c0=time.process_time_ns()
                out=solve(d,data,a)
                cpu=time.process_time_ns()-c0
                wall=time.perf_counter_ns()-w0
                samples[a]=[cpu,wall,out==expected]
            rows[d].append({"trial":trial,"order":order,"input_sha256":digest(data),"oracle_sha256":digest(expected),"samples":samples})
    summary={}
    for d,rr in rows.items():
        s={"exact":sum(row["samples"][a][2] for row in rr for a in ARMS),"total":90}
        for control in ("baseline","sham"):
            cpu=[row["samples"][control][0]/max(1,row["samples"]["optimized"][0]) for row in rr]
            wall=[row["samples"][control][1]/max(1,row["samples"]["optimized"][1]) for row in rr]
            wins=sum(x>1 for x in cpu)
            p=sum(math.comb(30,k) for k in range(wins,31))/2**30
            s[control]={"median_cpu_ratio":statistics.median(cpu),"median_wall_ratio":statistics.median(wall),"wins":wins,"p_one_sided":p,"passes_local":s["exact"]==90 and p<=.05/6}
        summary[d]=s
    return {"scope":"OFFLINE_PROXY_SINGLE_ENVIRONMENT","python":sys.version.split()[0],"platform":platform.system()+" "+platform.machine(),"seed":1101,"rows":rows,"summary":summary,"thermal":"UNKNOWN","energy":"UNKNOWN","learning_authority":False,"dispatch_authority":False}

if __name__=="__main__":
    print(json.dumps(run(),indent=2))
