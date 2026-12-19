"""Fit only native scalar bandwidth, then evaluate immutable independent trials.
No added simulator model. Polling/submit overhead remains inside the effective parameter.
"""
import argparse,collections,hashlib,json,statistics
from pathlib import Path

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def trials(root):
 complete=json.loads((root/'complete.json').read_text());assert complete['status']=='complete'
 rows=[json.loads(l) for l in (root/'trials.jsonl').read_text().splitlines()]
 assert len(rows)==complete['trials'] and all(r['verified'] for r in rows)
 metadata=json.loads((root/'metadata.json').read_text());counts=collections.Counter((r['case_index'],r['split']) for r in rows)
 assert len({r['case_index'] for r in rows})==metadata['case_count']
 for i in range(metadata['case_count']):
  assert counts[(i,'warmup')]==metadata['warmup'] and counts[(i,'measurement')]==metadata['measurements']
 return [r for r in rows if r['split']=='measurement']
def quantile(xs,p):
 xs=sorted(xs);at=(len(xs)-1)*p;i=int(at);j=min(i+1,len(xs)-1);return xs[i]+(xs[j]-xs[i])*(at-i)
def fit(root):
 rows=trials(root);assert all(r['case']['concurrency']==1 and not r['case']['mixed_state'] for r in rows)
 measurements=[x for r in rows for x in r['transfers']];assert all(x['kind']=='attention' and x['elapsed_ms']>0 for x in measurements)
 # Zero-intercept least squares t_ms=beta*bytes; no hidden startup-latency extension.
 beta=sum(x['bytes']*x['elapsed_ms'] for x in measurements)/sum(x['bytes']**2 for x in measurements)
 bandwidth_bytes_s=1000/beta
 d={'status':'calibration_frozen_awaiting_independent_validation','scope':'effective sender observed attention-only transfer bandwidth; not isolated wire bandwidth','native_field':'kv_transfer_bandwidth','native_value_GB_s':bandwidth_bytes_s/1e9,'bytes_per_second':bandwidth_bytes_s,'fit':'zero-intercept least squares on individual transfer post-start->observed-DONE intervals','source_job_id':json.loads((root/'metadata.json').read_text())['job_id'],'source_trials_sha256':sha(root/'trials.jsonl'),'plan_sha256':json.loads((root/'metadata.json').read_text())['plan_sha256'],'measurement_trials':len(rows),'fit_cases':sorted({r['case']['tokens'] for r in rows}),'native_kv_bytes_per_token':65536,'qualified_for_validation':False,'limitations':['Includes post/manual-progress/polling overhead','Layer-contiguous layout only; no random page fragmentation','No independent GDN state term in native scalar KV model','No calibrated network queue/compute overlap term']}
 with (root/'native_scalar_parameter.json').open('x') as f:f.write(json.dumps(d,indent=2)+'\n')
 print(json.dumps(d))
def validate(root,calibration):
 rows=trials(root);parameter_path=calibration/'native_scalar_parameter.json';p=json.loads(parameter_path.read_text());assert sha(calibration/'trials.jsonl')==p['source_trials_sha256']
 metadata=json.loads((root/'metadata.json').read_text());assert metadata['plan_sha256']==p['plan_sha256'];assert metadata['job_id']!=p['source_job_id']
 assert not set(p['fit_cases'])&{r['case']['tokens'] for r in rows}
 bw=p['bytes_per_second'];groups=collections.defaultdict(list)
 with (root/'paired_predictions.jsonl').open('x') as out:
  for row in rows:
   case=row['case'];components=collections.defaultdict(list)
   for x in row['transfers']:components[x['slot']].append(x)
   for slot,events in components.items():
    measured=(max(x['done_polled_ns'] for x in events)-min(x['start_ns'] for x in events))/1e6
    attention=sum(x['bytes'] for x in events if x['kind']=='attention');state=sum(x['bytes'] for x in events if x['kind']=='recurrent');predicted=1000*attention/bw
    pair={'tokens':case['tokens'],'concurrency':case['concurrency'],'mixed_state':case['mixed_state'],'sample':row['sample'],'slot':slot,'attention_bytes':attention,'recurrent_bytes':state,'real_observed_ms':measured,'native_attention_only_pred_ms':predicted,'signed_error_pct':100*(predicted-measured)/measured,'ape_pct':100*abs(predicted-measured)/measured,'diagnostic_all_payload_serial_ms':1000*(attention+state)/bw,'max_poll_interval_ms':max(x['poll_interval_ms'] for x in events),'scope':'per-request observed handoff service incl contention; native prediction has only attention bytes and scalar bandwidth'}
    out.write(json.dumps(pair)+'\n');groups[(case['tokens'],case['concurrency'],case['mixed_state'])].append(pair)
 cases=[]
 for key,pairs in sorted(groups.items()):
  apes=[r['ape_pct'] for r in pairs];cases.append({'tokens':key[0],'concurrency':key[1],'mixed_state':key[2],'pairs':len(pairs),'mean_APE_pct':statistics.mean(apes),'p95_APE_pct':quantile(apes,.95),'mean_signed_error_pct':statistics.mean(r['signed_error_pct'] for r in pairs),'mean_observed_ms':statistics.mean(r['real_observed_ms'] for r in pairs),'mean_poll_interval_ms':statistics.mean(r['max_poll_interval_ms'] for r in pairs),'meets_predeclared_transfer_target':statistics.mean(apes)<=15 and quantile(apes,.95)<=20})
 result={'status':'independent_validation_complete','native_parameter_frozen_sha256':sha(parameter_path),'calibration_job_id':p['source_job_id'],'validation_job_id':metadata['job_id'],'plan_sha256':p['plan_sha256'],'validation_trials_sha256':sha(root/'trials.jsonl'),'bandwidth_GB_s_unchanged':p['native_value_GB_s'],'cases':cases,'attention_only_C1_qualified':bool([r for r in cases if not r['mixed_state'] and r['concurrency']==1]) and all(r['meets_predeclared_transfer_target'] for r in cases if not r['mixed_state'] and r['concurrency']==1),'attention_only_all_concurrency_qualified':bool([r for r in cases if not r['mixed_state']]) and all(r['meets_predeclared_transfer_target'] for r in cases if not r['mixed_state']),'mixed_state_native_qualified':bool([r for r in cases if r['mixed_state']]) and all(r['meets_predeclared_transfer_target'] for r in cases if r['mixed_state']),'no_refit_on_validation':True,'target_scope':'predeclared per-case transfer target meanAPE<=15%,p95APE<=20%, not end-to-end accuracy','GPU_data_verified':True}
 (root/'validation.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--phase',choices=['calibration','validation'],required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--calibration',type=Path);a=p.parse_args();fit(a.root) if a.phase=='calibration' else validate(a.root,a.calibration)
