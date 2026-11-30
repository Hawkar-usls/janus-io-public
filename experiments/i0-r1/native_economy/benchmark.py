"""R1.9 fair outer timing, historical risk prediction; offline only."""
import hashlib, importlib.util, json, math, random, sys, time
from pathlib import Path
HASHES=('c306a1a1e63a11c7c8378e7cbd18fc0807bff963941e0347656a278987ff38f2','0b1ce331a3d23988bb20a6d689e3661c2f43c3f892620f1816e2a3061d553ad3','d0c9012399a183b234ed03ba7bd064850bffcfbdc41770ac8cc69bdefb1460b7','777bdb6b8f180584ebdb0de72cca23404c6055b54ed9ec2850b26f3bb04e18a2')
PORT=('binary','r15_frozen','r16_generic','r17_hybrid')
ARMS=('binary','index',*PORT[1:],'r18_selector','r19_pareto')
RISKS=(20000,250000)
def verified(path,h):
    b=Path(path).read_bytes()
    if hashlib.sha256(b).hexdigest()!=h: raise ValueError('hash mismatch')
    return b
def module(path,h,name):
    verified(path,h); s=importlib.util.spec_from_file_location(name,path); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
def over(s): return max(0,s['build_cpu_ns']-s['budget_ns']) if s['aborted'] else 0
def upper(k,n):
    z=1.6448536269514722; p=k/n
    return (p+z*z/(2*n)+z*math.sqrt(p*(1-p)/n+z*z/(4*n*n)))/(1+z*z/n)
def run(p18,p15,c16,c17):
    w=time.perf_counter_ns(); c=time.process_time_ns()
    old=json.loads(verified(p18,HASHES[0])); rules=json.loads(verified(p15,HASHES[1]))['rules']; m=module(c16,HASHES[2],'control'); hy=module(c17,HASHES[3],'hybrid')
    oldpolicy={(r['h'],r['risk_ns']):r['selected'] for r in old['policy']}; policy={}; predictions=[]
    for h in m.HS:
        for risk in RISKS:
            rr=[r for r in old['rows'] if r['h']==h and r['risk_ns']==risk]; means={a:sum(r['samples'][a]['cpu_ns'] for r in rr)/len(rr) for a in PORT}; eligible=[]
            for a in PORT[1:]:
                k=sum(over(r['samples'][a])>risk for r in rr); u=upper(k,len(rr)); ok=u<=.20 and means[a]<=.95*means['binary']
                predictions.append(dict(h=h,risk_ns=risk,arm=a,n=len(rr),breaches=k,upper=u,mean_cpu_ns=means[a],eligible=ok))
                if ok: eligible.append(a)
            policy[h,risk]=min(eligible,key=lambda a:(means[a],a)) if eligible else 'binary'
    setup_cpu=time.process_time_ns()-c; setup_wall=time.perf_counter_ns()-w
    rng=random.Random(19009); rows=[]
    for reg in m.REGS:
        for h in m.HS:
            for i in range(8):
                risk=RISKS[i%2]; v,q,e=m.make(h,reg,rng); order=list(ARMS); rng.shuffle(order); samples={}
                for a in order:
                    w=time.perf_counter_ns(); c=time.process_time_ns()
                    selected=policy.get((h,risk),'binary') if a=='r19_pareto' else oldpolicy.get((h,risk),'binary') if a=='r18_selector' else a
                    s=hy.hybrid(m,v,q,e,rules) if selected=='r17_hybrid' else m.measure(selected,v,q,e,rules)
                    cpu=time.process_time_ns()-c; wall=time.perf_counter_ns()-w
                    samples[a]=dict(s,inner_cpu_ns=s['cpu_ns'],inner_wall_ns=s['wall_ns'],cpu_ns=cpu,wall_ns=wall,selected=selected)
                rows.append(dict(regime=reg,h=h,trial=i,risk_ns=risk,order=order,input_sha256=m.digest([v,q]),oracle_sha256=m.digest(e),samples=samples))
    def summary(rr):
        return {a:dict(cpu_ns=sum(r['samples'][a]['cpu_ns'] for r in rr),wall_ns=sum(r['samples'][a]['wall_ns'] for r in rr),exact=sum(r['samples'][a]['exact'] for r in rr),breaches=None if a=='index' else sum(over(r['samples'][a])>r['risk_ns'] for r in rr),max_overshoot_ns=None if a=='index' else max(over(r['samples'][a]) for r in rr)) for a in ARMS}
    selected=[r for r in rows if r['samples']['r19_pareto']['selected']!='binary']; totals=summary(rows)
    return dict(scope='OFFLINE_PROXY',python=sys.version,prior_hashes=HASHES,policy=[dict(h=h,risk_ns=k,selected=a) for (h,k),a in policy.items()],predictions=predictions,rows=rows,totals=totals,by_risk={r:summary([x for x in rows if x['risk_ns']==r]) for r in RISKS},setup_cpu_ns=setup_cpu,setup_wall_ns=setup_wall,unique_inputs=len({r['input_sha256'] for r in rows}),exact=all(s['exact'] and s['output_sha256']==r['oracle_sha256'] for r in rows for s in r['samples'].values()),selected_nonbinary=len(selected),selected_breaches=sum(over(r['samples']['r19_pareto'])>r['risk_ns'] for r in selected),cost_with_setup_ns=totals['r19_pareto']['cpu_ns']+setup_cpu,historical_partial_calibration_cpu_ns=old['historical_partial_calibration_cpu_ns'],learning_authority=False,dispatch_authority=False)
if __name__=='__main__': print(json.dumps(run(*sys.argv[1:]),indent=2))
