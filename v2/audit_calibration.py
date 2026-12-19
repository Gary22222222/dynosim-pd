"""CPU-only audit of immutable independent hardware data. Never auto-qualifies profiles."""
import argparse,collections,hashlib,json,statistics,re
from pathlib import Path

def digest(path):
 h=hashlib.sha256()
 with path.open('rb') as f:
  for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
 return h.hexdigest()
def records(path):
 with path.open() as f:
  for n,line in enumerate(f,1):
   try:yield json.loads(line)
   except json.JSONDecodeError as e:raise ValueError(f'{path}:{n}: malformed record') from e

def audit_transfers(paths):
 pending={};completed=[];issues=[];enqueues=[];nsubmit=0
 for path in paths:
  # Keys include PID, notification, handle, and original start: reused handles never collide.
  for r in records(path):
   if r['event']=='enqueue':enqueues.append(r);continue
   key=(r['pid'],r.get('notif'),r.get('handle'),r.get('start_ns'))
   if r['event']=='submit':
    nsubmit+=1
    if key in pending:issues.append({'type':'duplicate_submit','key':list(key)})
    pending[key]=r
   elif r['event']=='completion_poll':
    original=pending.pop(key,None)
    if original is None:issues.append({'type':'unmatched_completion','key':list(key)});continue
    if r.get('state')!='DONE' or r.get('bytes') is None:
     issues.append({'type':'failed_or_unknown_bytes','key':list(key)});continue
    if r['bytes']!=original.get('bytes') or not r['start_ns']<=r['post_return_ns']<=r['done_polled_ns']:
     issues.append({'type':'invalid_completion','key':list(key)});continue
    # The preceding non-DONE poll is an observation bound, not exact hardware completion.
    lower=max(r['post_return_ns'],r.get('last_not_done_ns',r['post_return_ns']))
    completed.append({**r,'observed_elapsed_ms':(r['done_polled_ns']-r['start_ns'])/1e6,'completion_interval_width_ms':(r['done_polled_ns']-lower)/1e6,'room':str(r['notif']).split('_')[0]})
 groups={}
 for kind in sorted({r['kind'] for r in completed}):
  rows=[r for r in completed if r['kind']==kind]
  groups[kind]={'completed':len(rows),'byte_values':sorted({r['bytes'] for r in rows}),'mean_observed_elapsed_ms':statistics.mean(r['observed_elapsed_ms'] for r in rows),'mean_completion_interval_width_ms':statistics.mean(r['completion_interval_width_ms'] for r in rows)}
 return {'submitted':nsubmit,'matched_done':len(completed),'censored_at_capture_end':list(pending.values()),'issues':issues,'groups':groups,'enqueues':len(enqueues),'timing_boundary':'submission to first observed DONE; includes provider progress, contention and polling'},completed

def audit_memory(paths):
 result={}
 for path in paths:
  rows=list(records(path));first=rows[0];role=first['scenario']['role'];inventory=first.get('storage_inventory',[])
  cats=collections.Counter()
  for t in inventory:
   name=t['path'];cat='other'
   for prefix in ['weights','model_buffers','attention_pool','recurrent_pool','request_table']:
    if name.startswith(prefix+'.'):cat=prefix;break
   if str(t['device']).startswith('cuda'):cats[cat]+=t['storage_bytes']
  anomalies=[];observed={}
  for pool in ['attention','recurrent','requests']:
   values=[]
   for row in rows:
    entry=row.get('occupancy',{}).get(pool,{})
    if entry.get('size') is not None and entry.get('available') is not None:
     capacity=entry['size']
     if pool=='requests':
      tables=[t for t in inventory if t['path']=='request_table']
      if tables:capacity=tables[0]['shape'][0]-1  # padding row zero is not allocatable
     active=capacity-entry['available'];values.append(active)
     if active<0:anomalies.append({'pool':pool,'size':capacity,'available':entry['available'],'wall_ns':row['wall_ns']})
   observed[pool]={'min_used_from_declared_size':min(values) if values else None,'max_used_from_declared_size':max(values) if values else None,'valid':bool(values) and min(values)>=0}
  result[role]={'samples':len(rows),'deduplicated_cuda_storage_bytes':dict(cats),'pool_capacities':first['pool_capacities'],'occupancy':observed,'negative_used_samples':len(anomalies),'anomaly_examples':anomalies[:3], 'allocator_reserved_range':[min(r['allocator']['reserved'] for r in rows),max(r['allocator']['reserved'] for r in rows)],'host_rss_range':[min(r['host_process_rss_bytes'] for r in rows),max(r['host_process_rss_bytes'] for r in rows)],'qualified_for_validation':False}
 return result

def run(bases,out):
 out.mkdir(parents=True,exist_ok=True);source={};jobs=[];config_groups=collections.defaultdict(list);all_requests=[];transfers={};memories={};done=[]
 for base in bases:
  job=base.name.split('_')[-1];jobs.append(job)
  files=[base/'calibration/requests.jsonl',*sorted((base/'transfer').glob('*.jsonl')),*sorted((base/'memory').glob('*.jsonl'))]
  for p in files:source[str(p)]=digest(p)
  seen=set()
  for r in records(files[0]):
   if r['rid'] in seen:raise ValueError('Duplicate request '+r['rid'])
   seen.add(r['rid'])
   key=(r['server_meta']['prompt_tokens'],int(re.search(r'-c(\d+)-o',r['rid']).group(1)),r['output_tokens'])
   valid=r['success'] and r.get('completion_tokens')==r['output_tokens']==len(r['output_ids'])
   config_groups[key].append({'job_id':job,'rid':r['rid'],'phase':r['phase'],'valid':valid,'sample':r['turn']})
   all_requests.append(r)
  transfers[job],completed=audit_transfers(sorted((base/'transfer').glob('*.jsonl')));done.extend({'source_job_id':job,**r} for r in completed)
  memories[job]=audit_memory(sorted((base/'memory').glob('*.jsonl')))
 configs=[]
 for key,rows in sorted(config_groups.items()):
  batches=collections.defaultdict(list)
  for r in rows:batches[(r['job_id'],r['phase'],r['sample'])].append(r)
  batch_ok=all(len(rs)==key[1] and all(r['valid'] for r in rs) for rs in batches.values())
  counts=collections.Counter(r['phase'] for r in rows)
  configs.append({'context':key[0],'concurrency':key[1],'output':key[2],'requests':dict(counts),'measurement_batches':counts['measurement']//key[1],'source_job_ids':sorted({r['job_id'] for r in rows}),'complete_batches_valid':batch_ok,'request_count_coverage_passed':batch_ok and counts['measurement']==30*key[1]})
 result={'origin':'independent_hardware_calibration','source_job_ids':jobs,'raw_source_sha256':source,'configurations':configs,'request_coverage_passed':len(configs)==24 and all(c['request_count_coverage_passed'] for c in configs),'transfers':transfers,'memory':memories,'qualified_for_validation':False,'remaining_checks':['request-to-room mapping and prefill/chunk overlap','transfer model held-out residuals and polling uncertainty','memory workspace attribution and active/request-pool semantics','GH200 timing shape holdout','native scheduler/timing/state and causal session replay integration']}
 (out/'audit.json').write_text(json.dumps(result,indent=2)+'\n')
 with (out/'matched_transfers.jsonl').open('w') as f:
  for r in done:f.write(json.dumps(r)+'\n')
 print(json.dumps({'configs':len(configs),'request_coverage_passed':result['request_coverage_passed'],'transfer_matches':len(done),'transfer_issues':sum(len(x['issues']) for x in transfers.values()),'censored':sum(len(x['censored_at_capture_end']) for x in transfers.values()),'output':str(out/'audit.json')}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--runs',nargs='+',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.runs,a.output)
