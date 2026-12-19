"""Validated real-run summaries and signed-error pairing; no fabricated simulated values."""
import argparse,collections,csv,json,math,random,statistics
from pathlib import Path
METRICS=['ttft_ms','tpot_ms','e2e_ms']
def percentile(xs,p):
    if not xs:return None
    xs=sorted(xs);k=(len(xs)-1)*p;lo=int(k);hi=min(lo+1,len(xs)-1);return xs[lo]+(xs[hi]-xs[lo])*(k-lo)
def summarize(root):
    rows=[]
    for path in sorted(root.glob('C_rep*/*/manifest.json')):
        m=json.loads(path.read_text())
        if m.get('status')!='complete':continue
        records=[json.loads(line) for line in (path.parent/'measurement.requests.jsonl').read_text().splitlines()]
        if len(records)!=100 or any(not r['success'] for r in records):raise ValueError('Invalid completed manifest: '+str(path))
        if m['measurement']['successful']!=100 or m['warmup']['successful']!=16:raise ValueError('Count mismatch')
        key={'track':m['track'],'rep':m['rep'],'concurrency':m['concurrency'],'config_sha256':m['config_sha256'],'trace_sha256':m['trace_sha256']}
        for metric in METRICS:
            xs=[r[metric] for r in records if r.get(metric) is not None]
            for name,value in [('mean',statistics.mean(xs) if xs else None),('p50',percentile(xs,.5)),('p95',percentile(xs,.95)),('p99',percentile(xs,.99))]:rows.append({**key,'metric':metric,'statistic':name,'unit':'ms','real':value,'valid_samples':len(xs)})
        rows.append({**key,'metric':'request_throughput','statistic':'mean','unit':'requests/s','real':100/m['measurement']['wall_s'],'valid_samples':100})
        rows.append({**key,'metric':'output_cap_fraction','statistic':'mean','unit':'fraction','real':sum(r['hit_output_cap'] for r in records)/100,'valid_samples':100})
    return rows
def paired(real,sim):
    keys=['track','rep','concurrency','config_sha256','trace_sha256','metric','statistic','unit']
    index={tuple(str(r[k]) for k in keys):r for r in sim}
    if len(index)!=len(sim):raise ValueError('Duplicate simulation summary keys')
    out=[]
    for r in real:
        k=tuple(str(r[x]) for x in keys)
        if k not in index:raise ValueError('Missing simulation pair: '+repr(k))
        v=float(index[k]['sim']);a=r['real']
        if not math.isfinite(v) or v<0:raise ValueError('Invalid simulation value')
        result={**r,'sim':v,'signed_error_pct':None if a in [None,0] else 100*(v-a)/a,'ape_pct':None if a in [None,0] else 100*abs(v-a)/a};out.append(result)
    return out
def hierarchical_mean_ci(run_records,metric,seed=42,draws=2000):
    rng=random.Random(seed);means=[]
    if len(run_records)<3:raise ValueError('Need three independent runs before confidence interval')
    grouped=[]
    for records in run_records:
        groups=collections.defaultdict(list)
        for r in records:
            if r.get(metric) is not None:groups[r['session_id']].append(r[metric])
        if not groups:raise ValueError('No valid session samples')
        grouped.append(list(groups.values()))
    for _ in range(draws):
        values=[]
        for _ in grouped:
            sessions=rng.choice(grouped)
            for _ in sessions:values.extend(rng.choice(sessions))
        means.append(statistics.mean(values))
    return {'lower':percentile(means,.025),'upper':percentile(means,.975),'method':'run then session bootstrap; correlated turns kept together','draws':draws,'seed':seed}
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('output',type=Path);p.add_argument('--sim',type=Path);a=p.parse_args();rows=summarize(a.root)
    if not rows:raise SystemExit('No qualified complete v2 runs; refusing empty result report')
    if a.sim:rows=paired(rows,list(csv.DictReader(a.sim.open())))
    with a.output.open('x',newline='') as f:w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
