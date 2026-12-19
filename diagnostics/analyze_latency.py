"""Read existing logs; never equate decode transfer wait to pure RDMA duration."""
import argparse,ast,collections,csv,json,re,statistics
from pathlib import Path

def quantile(xs,p):
 if not xs:return None
 xs=sorted(xs);k=(len(xs)-1)*p;i=int(k);j=min(i+1,len(xs)-1);return xs[i]+(xs[j]-xs[i])*(k-i)
def stats(xs):
 return {'n':len(xs),'mean':statistics.mean(xs) if xs else None,'p50':quantile(xs,.5),'p95':quantile(xs,.95)}
def parse_log(path):
 requests={};events=collections.defaultdict(dict);duplicates=[]
 def event(rid,name,ns):
  if name in events[rid] and events[rid][name]!=ns:duplicates.append({'rid':rid,'event':name,'old':events[rid][name],'new':ns})
  events[rid].setdefault(name,ns)
 with path.open() as stream:
  for line in stream:
   if 'ReqTimeStats(' in line:
    match=re.search(r'ReqTimeStats\((.*?)\): (.*)',line)
    if not match:continue
    head,tail=match.groups();d={k:v for k,v in re.findall(r'(\w+)=([^,]+)',head)}
    if 'rid' not in d:continue
    rid=d['rid'];d.update(dict(re.findall(r'(\w+)=([^,]+)',tail)))
    for key in list(d):
     val=d[key].strip()
     if val.endswith('ms'):
      try:d[key+'_ms']=float(val[:-2])
      except ValueError:pass
     elif key in ['input_len','cached_input_len','output_len','bootstrap_room']:
      try:d[key]=int(val)
      except ValueError:pass
     elif key=='transfer_total':
      try:d['transfer_total_MB']=float(val.split()[0])
      except ValueError:pass
    if rid in requests:duplicates.append({'rid':rid,'event':'ReqTimeStats'})
    requests.setdefault(rid,d)
   if 'DECODE_KV_COMPLETE ' in line or 'DECODE_BATCH_ADMIT ' in line:
    match=re.search(r'(DECODE_KV_COMPLETE|DECODE_BATCH_ADMIT) rid=(\S+).*ts_ns=(\d+)',line)
    if match:event(match[2],match[1],int(match[3]))
   elif 'DECODE_KV_READY ' in line:
    match=re.search(r'rids=(\[.*?\]) ts_ns=(\d+)',line)
    if match:
     for rid in ast.literal_eval(match[1]):event(rid,'DECODE_KV_READY',int(match[2]))
 return requests,events,duplicates

def analyze(root):
 decode,events,dd=parse_log(root/'decode.log');prefill,_,pd=parse_log(root/'prefill.log');by_room=collections.defaultdict(list)
 for row in prefill.values():
  if row.get('bootstrap_room',0):by_room[row['bootstrap_room']].append(row)
 rows=[];issues=[]
 for c in [1,2,4,8]:
  for line in (root/f'c{c}/measurement.requests.jsonl').open():
   x=json.loads(line);rid=x['rid'];d=decode.get(rid);e=events.get(rid,{})
   row={'rid':rid,'concurrency':c,'issue':x['issue'],'turn':x['trace_turn'],'session_index':x['session_id'].rsplit('-',1)[-1],'ttft_ms':x['ttft_ms'],'tpot_ms':x['tpot_ms'],'input_tokens':x['server_meta']['prompt_tokens'],'input_sha256':x['input_sha256'],'partition_valid':False}
   if d:
    row['bootstrap_room']=d['bootstrap_room'];ps=by_room.get(d['bootstrap_room'],[])
    if len(ps)==1:
     p=ps[0];row.update(prefill_queue_ms=p.get('queue_duration_ms'),prefill_forward_window_ms=p.get('forward_duration_ms'),prefill_bootstrap_ms=p.get('bootstrap_duration_ms'),prefill_cached_tokens=p['cached_input_len'],prefill_input_tokens=p['input_len'],transfer_total_MB=p.get('transfer_total_MB'))
    else:issues.append({'rid':rid,'problem':'prefill room join count','count':len(ps)})
    for key in ['bootstrap_duration','alloc_wait_duration','transfer_duration','queue_duration']:
     row['decode_'+key+'_ms']=d.get(key+'_ms')
   else:issues.append({'rid':rid,'problem':'missing decode request stats'})
   needed=['DECODE_KV_COMPLETE','DECODE_KV_READY','DECODE_BATCH_ADMIT']
   if all(k in e for k in needed):
    boundaries=[x['start_ns']]+[e[k] for k in needed]+[x['first_token_ns']]
    if boundaries==sorted(boundaries):
     values=[(b-a)/1e6 for a,b in zip(boundaries,boundaries[1:])]
     names=['before_kv_complete_ms','kv_complete_to_ready_ms','kv_ready_to_admit_ms','admit_to_first_token_ms']
     row.update(zip(names,values));row['partition_valid']=True
     if abs(sum(values)-x['ttft_ms'])>1e-6:raise ValueError('Partition sum mismatch')
    else:issues.append({'rid':rid,'problem':'nonmonotonic observed boundaries','boundaries':boundaries})
   else:issues.append({'rid':rid,'problem':'missing boundary markers','missing':[k for k in needed if k not in e]})
   row['length_bucket']='lt2K' if row['input_tokens']<2048 else '2K_to8K' if row['input_tokens']<8192 else 'ge8K'
   rows.append(row)
 metrics=['ttft_ms','tpot_ms','before_kv_complete_ms','kv_complete_to_ready_ms','kv_ready_to_admit_ms','admit_to_first_token_ms','prefill_queue_ms','prefill_forward_window_ms','prefill_bootstrap_ms','decode_alloc_wait_duration_ms','decode_transfer_duration_ms','decode_queue_duration_ms','transfer_total_MB','input_tokens']
 summaries=[];buckets=[]
 for c in [1,2,4,8]:
  group=[x for x in rows if x['concurrency']==c]
  for metric in metrics:
   summaries.append({'concurrency':c,'metric':metric,**stats([x[metric] for x in group if x.get(metric) is not None])})
  valid=[x for x in group if x.get('prefill_input_tokens')]
  summaries.append({'concurrency':c,'metric':'prefill_cached_token_fraction','n':len(valid),'mean':sum(x['prefill_cached_tokens'] for x in valid)/sum(x['prefill_input_tokens'] for x in valid),'p50':None,'p95':None})
  for bucket in ['lt2K','2K_to8K','ge8K']:
   sub=[x for x in group if x['length_bucket']==bucket]
   for metric in ['ttft_ms','before_kv_complete_ms','prefill_forward_window_ms']:
    buckets.append({'concurrency':c,'length_bucket':bucket,'metric':metric,**stats([x[metric] for x in sub if x.get(metric) is not None])})
 paired=collections.defaultdict(dict)
 for r in rows:paired[(r['session_index'],r['issue'],r['turn'])][r['concurrency']]=r
 equivalence=[]
 for key,levels in paired.items():
  if len(levels)!=4:raise ValueError('Missing paired source turn')
  equivalence.append({'case':list(key),'input_token_counts':{str(c):r['input_tokens'] for c,r in levels.items()},'input_ids_identical_across_levels':len({r['input_sha256'] for r in levels.values()})==1})
 return {'rows':rows,'summaries':summaries,'length_buckets':buckets,'join_issues':issues,'duplicate_events':dd+pd,'paired_source_cases':equivalence,'note':'Non-overlapping observed boundaries partition TTFT. Prefill stats and decode transfer_duration are nested windows, not additive pure compute/RDMA.'}
def write_csv(path,rows):
 if not rows:return
 keys=list(dict.fromkeys(k for r in rows for k in r))
 with path.open('w',newline='') as f:w=csv.DictWriter(f,fieldnames=keys);w.writeheader();w.writerows(rows)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('root',type=Path);p.add_argument('output',type=Path);a=p.parse_args();d=analyze(a.root);a.output.mkdir(parents=True,exist_ok=False)
 for name in ['rows','summaries','length_buckets']:write_csv(a.output/(name+'.csv'),d[name])
 (a.output/'audit.json').write_text(json.dumps({k:v for k,v in d.items() if k not in ['rows','summaries','length_buckets']},indent=2)+'\n')
 print(json.dumps({'requests':len(d['rows']),'partition_valid':sum(r['partition_valid'] for r in d['rows']),'join_issues':len(d['join_issues']),'duplicate_events':len(d['duplicate_events'])}))
 for c in [1,2,4,8]:
  print(c,json.dumps({r['metric']:r['mean'] for r in d['summaries'] if r['concurrency']==c}))
