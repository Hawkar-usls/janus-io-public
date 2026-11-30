"""R1.8 frozen portfolio experiment, offline only."""
import hashlib, importlib.util, json, random, sys, time, platform
from pathlib import Path
H15='0b1ce331a3d23988bb20a6d689e3661c2f43c3f892620f1816e2a3061d553ad3'
H17='bf0fdd3fe3103a4dd22cda36e6d980cc927295141fec271ed6b3669d75a8fe02'
C16='d0c9012399a183b234ed03ba7bd064850bffcfbdc41770ac8cc69bdefb1460b7'
C17='777bdb6b8f180584ebdb0de72cca23404c6055b54ed9ec2850b26f3bb04e18a2'
PORT=('binary','r15_frozen','r16_generic','r17_hybrid'); ARMS=('binary','index',*PORT[1:],'r18_selector'); RISKS=(20000,250000)
def verify(path, expected):
    b=Path(path).read_bytes()
    if hashlib.sha256(b).hexdigest()!=expected: raise ValueError('digest mismatch: '+str(path))
    return b

def module(path,expected,name):
    verify(path,expected); spec=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m

def over(s):
    return max(0,s['build_cpu_ns']-s['budget_ns']) if s['aborted'] else 0

def run(p15,p17,c16,c17):
    w=time.perf_counter_ns(); c=time.process_time_ns()
    rules=json.loads(verify(p15,H15))['rules']; prev=json.loads(verify(p17,H17)); m=module(c16,C16,'control'); hy=module(c17,C17,'hybrid'); policy={}; historical={}
    for h in m.HS:
        rr=[r for r in prev['rows'] if r['h']==h]; hist={a:{'mean_cpu_ns':sum(r['samples'][a]['cpu_ns'] for r in rr)/len(rr),'max_overshoot_ns':max(over(r['samples'][a]) for r in rr)} for a in PORT}; historical[h]=hist
        for risk in RISKS:
            feasible=[a for a in PORT[1:] if hist[a]['max_overshoot_ns']<=risk and hist[a]['mean_cpu_ns']<=.95*hist['binary']['mean_cpu_ns']]
            policy[h,risk]=min(feasible,key=lambda a:hist[a]['mean_cpu_ns']) if feasible else 'binary'
    setup_cpu=time.process_time_ns()-c; setup_wall=time.perf_counter_ns()-w
    rng=random.Random(18008); rows=[]
    def execute(a,v,q,e): return hy.hybrid(m,v,q,e,rules) if a=='r17_hybrid' else m.measure(a,v,q,e,rules)
    for reg in m.REGS:
        for h in m.HS:
            for i in range(8):
                risk=RISKS[i%2]; v,q,e=m.make(h,reg,rng); order=list(ARMS); rng.shuffle(order); samples={}
                for a in order:
                    if a!='r18_selector': samples[a]=execute(a,v,q,e); continue
                    w=time.perf_counter_ns(); c=time.process_time_ns(); selected=policy.get((len(q),risk),'binary'); lookup=time.process_time_ns()-c
                    s=execute(selected,v,q,e); cpu=time.process_time_ns()-c; wall=time.perf_counter_ns()-w
                    samples[a]=dict(s,cpu_ns=cpu,wall_ns=wall,selected=selected,lookup_cpu_ns=lookup)
                rows.append(dict(regime=reg,h=h,trial=i,risk_ns=risk,order=order,input_sha256=m.digest([v,q]),oracle_sha256=m.digest(e),samples=samples))
    def summary(rr):
        return {a:dict(cpu_ns=sum(r['samples'][a]['cpu_ns'] for r in rr),wall_ns=sum(r['samples'][a]['wall_ns'] for r in rr),exact=sum(r['samples'][a]['exact'] for r in rr),breaches=None if a=='index' else sum(over(r['samples'][a])>r['risk_ns'] for r in rr),max_overshoot_ns=None if a=='index' else max(over(r['samples'][a]) for r in rr)) for a in ARMS}
    totals=summary(rows); regret=[r['samples']['r18_selector']['cpu_ns']-min(r['samples'][a]['cpu_ns'] for a in PORT if over(r['samples'][a])<=r['risk_ns']) for r in rows]
    return dict(scope='OFFLINE_PROXY_SINGLE_ENVIRONMENT',python=sys.version,platform=platform.platform(),prior_hashes=[H15,H17,C16,C17],policy=[dict(h=h,risk_ns=risk,selected=a) for (h,risk),a in policy.items()],historical=historical,setup_cpu_ns=setup_cpu,setup_wall_ns=setup_wall,new_calibration_cpu_ns=0,rows=rows,totals=totals,by_risk={r:summary([x for x in rows if x['risk_ns']==r]) for r in RISKS},by_regime={reg:summary([x for x in rows if x['regime']==reg]) for reg in m.REGS},unique_inputs=len({r['input_sha256'] for r in rows}),exact=all(s['exact'] and s['output_sha256']==r['oracle_sha256'] for r in rows for s in r['samples'].values()),signed_regret_ns=sum(regret),positive_regret_ns=sum(max(0,x) for x in regret),lookup_cpu_ns=sum(r['samples']['r18_selector']['lookup_cpu_ns'] for r in rows),cost_with_setup_ns=totals['r18_selector']['cpu_ns']+setup_cpu,historical_partial_calibration_cpu_ns=prev['historical_partial_calibration_cpu_ns'],learning_authority=False,dispatch_authority=False,thermal='UNKNOWN',energy='UNKNOWN')
if __name__=='__main__': print(json.dumps(run(*sys.argv[1:]),indent=2))
