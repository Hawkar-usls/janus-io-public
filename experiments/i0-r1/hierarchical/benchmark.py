"""R1.7 hierarchical microprobe. Offline proxy, no production authority."""
import hashlib, importlib.util, json, platform, random, sys, time
from pathlib import Path
H15='0b1ce331a3d23988bb20a6d689e3661c2f43c3f892620f1816e2a3061d553ad3'
H16='0489bf3256cffc1d38e76cb651b849725530490cab940b69a2b4ed2d32b1b2c0'
HC='d0c9012399a183b234ed03ba7bd064850bffcfbdc41770ac8cc69bdefb1460b7'
def verified(path, expected):
    data=Path(path).read_bytes()
    if hashlib.sha256(data).hexdigest()!=expected: raise ValueError('digest mismatch: '+str(path))
    return data

def hybrid(m,v,q,e,rules):
    w=time.perf_counter_ns(); c=time.process_time_ns(); r=rules[str(len(q))]
    hp=bp=ip=build_ns=count=used=0; cap=None; abort=False; route='binary'; blocks=[]
    if r['lower_ns']<=5000: out=m.binary(v,q)
    else:
        p=time.process_time_ns(); flag=len({hash(v[i]) for i in range(0,len(v),len(v)//32)})<24; hp=time.process_time_ns()-p
        if flag: route='hash_reject'; out=m.binary(v,q)
        else:
            p=time.process_time_ns(); out=m.binary(v,q[:64]); bp=time.process_time_ns()-p; used=64
            cap=min(r['budget_ns'],max(1000,int(.5*bp*(len(q)-used)/used)))
            t=time.process_time_ns(); s=set(); chunk=16; worst=1.
            while count<len(v):
                remaining=cap-(time.process_time_ns()-t)
                if remaining<=0: abort=True; break
                k=min(chunk,len(v)-count); t0=time.process_time_ns(); s.update(v[count:count+k]); dt=time.process_time_ns()-t0
                count+=k; blocks.append(k); worst=max(worst,dt/k)
                remaining=cap-(time.process_time_ns()-t)
                if remaining<=0: abort=True; break
                chunk=max(1,min(128,int(.5*remaining/worst)))
            if abort:
                del s; build_ns=time.process_time_ns()-t; route='build_abort'; out.extend(m.binary(v,q[used:]))
            else:
                build_ns=time.process_time_ns()-t
                p=time.process_time_ns(); sample=[x in s for x in q[used:used+64]]; ip=time.process_time_ns()-p
                out.extend(sample); used+=len(sample)
                if ip/len(sample)<bp/64: route='index'; out.extend(x in s for x in q[used:]); del s
                else: route='query_fallback'; del s; out.extend(m.binary(v,q[used:]))
    cpu=time.process_time_ns()-c; wall=time.perf_counter_ns()-w
    return dict(cpu_ns=cpu,wall_ns=wall,route=route,hash_probe_cpu_ns=hp,binary_probe_cpu_ns=bp,index_probe_cpu_ns=ip,build_cpu_ns=build_ns,build_keys=count,budget_ns=cap,aborted=abort,block_count=len(blocks),min_block=min(blocks,default=0),max_block=max(blocks,default=0),last_block=blocks[-1] if blocks else 0,reused_query_answers=used,exact=out==e,output_sha256=m.digest(out))

def run(p15,p16,control):
    w=time.perf_counter_ns(); c=time.process_time_ns()
    prior=json.loads(verified(p15,H15)); prev=json.loads(verified(p16,H16)); verified(control,HC)
    spec=importlib.util.spec_from_file_location('control',control); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    rules=prior['rules']; setup_cpu=time.process_time_ns()-c; setup_wall=time.perf_counter_ns()-w
    rng=random.Random(17007); arms=(*m.ARMS,'r17_hybrid'); rows=[]
    for reg in m.REGS:
        for h in m.HS:
            for i in range(12):
                v,q,e=m.make(h,reg,rng); order=list(arms); rng.shuffle(order)
                samples={a:hybrid(m,v,q,e,rules) if a=='r17_hybrid' else m.measure(a,v,q,e,rules) for a in order}
                rows.append(dict(regime=reg,h=h,trial=i,order=order,input_sha256=m.digest([v,q]),oracle_sha256=m.digest(e),samples=samples))
    def summary(rr): return {a:dict(cpu_ns=sum(r['samples'][a]['cpu_ns'] for r in rr),wall_ns=sum(r['samples'][a]['wall_ns'] for r in rr),exact=sum(r['samples'][a]['exact'] for r in rr)) for a in arms}
    def stats(a):
        ss=[r['samples'][a] for r in rows]; ab=[s for s in ss if s['aborted']]; over=[max(0,s['build_cpu_ns']-s['budget_ns']) for s in ab]
        return dict(aborts=len(ab),max_overshoot_ns=max(over,default=0),sum_overshoot_ns=sum(over),mean_overshoot_ns=sum(over)/len(over) if over else None,routes={k:sum(s['route']==k for s in ss) for k in sorted({s['route'] for s in ss})})
    totals=summary(rows); own=totals['r17_hybrid']['cpu_ns']; history=prev['historical_calibration_cpu_ns']
    return dict(scope='OFFLINE_PROXY_SINGLE_ENVIRONMENT',python=sys.version.split()[0],platform=platform.platform(),prior_sha256=[H15,H16],control_sha256=HC,setup_cpu_ns=setup_cpu,setup_wall_ns=setup_wall,calibration_cpu_ns=0,historical_partial_calibration_cpu_ns=history,rows=rows,totals=totals,by_regime={reg:summary([r for r in rows if r['regime']==reg]) for reg in m.REGS},unique_inputs=len({r['input_sha256'] for r in rows}),exact=all(s['exact'] and s['output_sha256']==r['oracle_sha256'] for r in rows for s in r['samples'].values()),budget_stats={a:stats(a) for a in arms[2:]},hybrid_probe_cpu_ns={k:sum(r['samples']['r17_hybrid'][k] for r in rows) for k in ('hash_probe_cpu_ns','binary_probe_cpu_ns','index_probe_cpu_ns')},hybrid_reused_answers=sum(r['samples']['r17_hybrid']['reused_query_answers'] for r in rows),wins={a:sum(r['samples']['r17_hybrid']['cpu_ns']<r['samples'][a]['cpu_ns'] for r in rows) for a in arms[:-1]},cost_with_setup_ns=own+setup_cpu,cost_with_history_ns=own+setup_cpu+history,learning_authority=False,dispatch_authority=False,thermal='UNKNOWN',energy='UNKNOWN')
if __name__=='__main__': print(json.dumps(run(*sys.argv[1:]),indent=2))
