"""Lossless full-prompt trace adaptation and native session-concurrency qualification.
No simulator modifications or custom performance model. Natural output caps are only
mechanism fixtures until actual natural output lengths are supplied.
"""
import argparse,collections,hashlib,importlib.metadata,json,time
from pathlib import Path
from dynamo.replay.api import run_trace_replay
from dynamo.replay.config import load_engine_args

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def lcp(a,b):
 for i,(x,y) in enumerate(zip(a,b)):
  if x!=y:return i
 return min(len(a),len(b))
def peak(intervals):
 events=[]
 for start,end in intervals:
  if end-start<1e-6:continue
  events.extend([(round(start,6),1),(round(end,6),-1)])
 active=maximum=0
 for _,change in sorted(events,key=lambda v:(v[0],v[1])):active+=change;maximum=max(maximum,active)
 return maximum

def adapt(rows,out):
 # Exact trie interning, not token-ID-as-block-ID and not probabilistic hashing.
 # Key=(complete parent-prefix identity, token); IDs are global across both phases.
 nodes={};encoded=[]
 for r in rows:
  parent=0;ids=[]
  for token in r['input_ids']:
   key=(parent,token)
   if key not in nodes:nodes[key]=len(nodes)+1
   parent=nodes[key];ids.append(parent)
  encoded.append(ids)
 pair_count=0
 for i in range(len(rows)):
  for j in range(i):
   assert lcp(rows[i]['input_ids'],rows[j]['input_ids'])==lcp(encoded[i],encoded[j])
   pair_count+=1
 for phase in ['warmup','measurement']:
  trace=[];original=[]
  for r,ids in zip(rows,encoded):
   if r['phase']!=phase:continue
   x={'request_id':r['rid'],'session_id':r['session_id'],'input_length':len(r['input_ids']),'output_length':r['output_tokens'],'hash_ids':ids}
   if r['turn']==0:x['timestamp']=0
   else:x['delay']=r.get('tool_delay_ms',0)
   trace.append(x);original.append(r)
  p=out/f'{phase}.mooncake.jsonl'
  p.write_text(''.join(json.dumps(x,separators=(',',':'))+'\n' for x in trace))
  saved=[json.loads(l) for l in p.read_text().splitlines()]
  assert len(saved)==len(original)
  for a,b in zip(original,saved):assert len(a['input_ids'])==b['input_length']==len(b['hash_ids']) and a['output_tokens']==b['output_length']
 return {'requests_all_phases':len(rows),'prefix_pairs_verified':pair_count,'unique_prefix_nodes':len(nodes),'max_prompt_tokens':max(len(r['input_ids']) for r in rows),'full_prompt_preserved':True,'all_pair_token_lcp_equals_block_lcp':True,'input_truncated':False}

def qualify_report(report,source,concurrency):
 expected={(r['session_id'],r['turn']):r for r in source if r['phase']=='measurement'}
 actual={(r['session_id'],r['turn_index']):r for r in report['per_request']}
 assert len(actual)==len(report['per_request'])==len(expected), 'Missing/duplicate request identities'
 assert set(actual)==set(expected), 'Session/turn mapping mismatch'
 sessions=collections.defaultdict(list);errors=[]
 for key,r in actual.items():
  original=expected[key]
  assert r['input_length']==len(original['input_ids']), 'Prompt length changed'
  assert r['output_length']==original['output_tokens'], 'Output length changed'
  assert r['terminal_status']=='completed', 'Request not completed'
  assert r.get('decode_reused_input_tokens',0)==0, 'Decode prefix caching unexpectedly active'
  sessions[key[0]].append(r)
 delay_checks=0;gaps=[]
 for sid,rs in sessions.items():
  rs.sort(key=lambda r:r['turn_index'])
  assert [r['turn_index'] for r in rs]==list(range(len(rs)))
  for prev,nxt in zip(rs,rs[1:]):
   gap=nxt['arrival_time_ms']-prev['terminal_time_ms'];required=expected[(sid,nxt['turn_index'])].get('tool_delay_ms',0)
   assert abs(gap-required)<1e-5, f'Completion/tool gate mismatch: {gap} vs {required}'
   gaps.append(gap);delay_checks+=1
 session_peak=peak([(min(r['arrival_time_ms'] for r in rs),max(r['terminal_time_ms'] for r in rs)) for rs in sessions.values()])
 request_peak=peak([(r['arrival_time_ms'],r['terminal_time_ms']) for r in actual.values()])
 assert session_peak==min(concurrency,len(sessions)), f'Session concurrency {session_peak} != {concurrency}'
 assert request_peak<=concurrency, 'Request concurrency exceeds cap'
 assert report['summary']['completed_requests']==len(expected)
 return {'passed':True,'measurement_requests':len(expected),'sessions':len(sessions),'turn_completion_delay_checks':delay_checks,'required_concurrency':concurrency,'peak_active_sessions_including_tool_wait':session_peak,'peak_inflight_requests':request_peak,'observed_tool_wait_ms':sorted({round(x,6) for x in gaps}),'all_prompt_and_output_lengths_preserved':True,'decode_cache_reuse_zero':True}

def run(manifest_path,profile_path,out):
 out.mkdir(parents=True,exist_ok=False);manifest=json.loads(manifest_path.read_text());profile=json.loads(profile_path.read_text());results=[];beg=time.perf_counter()
 # Diagnostic consumption only: bandwidth is a declared fixture, not measured B.
 common_bandwidth=10.
 for entry in manifest['files']:
  p=Path(entry['file']);assert sha(p)==entry['sha256'],'Frozen input hash mismatch'
  rows=[json.loads(l) for l in p.read_text().splitlines()];assert len(rows)==entry['requests']
  case=out/p.stem;case.mkdir();converted=adapt(rows,case);concurrency=rows[0]['concurrency'];track=rows[0]['track']
  p_args={**profile['workers']['prefill'],'worker_type':'prefill','kv_transfer_bandwidth':common_bandwidth}
  d_args={**profile['workers']['decode'],'worker_type':'decode','kv_transfer_bandwidth':common_bandwidth}
  report=None
  try:
   report=run_trace_replay([str(case/'measurement.mooncake.jsonl')],prefill_engine_args=load_engine_args(p_args),decode_engine_args=load_engine_args(d_args),num_prefill_workers=1,num_decode_workers=1,replay_mode='offline',trace_format='mooncake',trace_block_size=1,replay_concurrency=concurrency,capture_per_request=True).to_dict()
   checks=qualify_report(report,rows,concurrency)
   (case/'native_report.json').write_text(json.dumps(report,indent=2)+'\n')
   result={'case':p.stem,'track':track,'source_sha256':entry['sha256'],'conversion':converted,'runtime':checks,'natural_output_scope':'planned512-token cap fixture only; actual realized natural lengths not available' if track=='natural' else 'exact frozen controlled output length','warmup_scope':'warmup inputs converted and prefix checked; not executed before this cold measurement replay','status':'passed_mechanism'}
  except Exception as exc:
   result={'case':p.stem,'track':track,'conversion':converted,'status':'failed','error':repr(exc)}
   if report is not None:(case/'native_report.json').write_text(json.dumps(report,indent=2)+'\n')
  results.append(result);(out/'progress.json').write_text(json.dumps(results,indent=2)+'\n');print(json.dumps({k:result[k] for k in ['case','status']} | ({'runtime':result['runtime']} if 'runtime' in result else {'error':result['error']})),flush=True)
 summary={'scope':'native SGLang1P1D full-prompt session mechanism and immutable input mapping; not accuracy or formal warmed benchmark','versions':{x:importlib.metadata.version(x) for x in ['ai-dynamo','ai-dynamo-runtime','aisimulate']},'input_manifest_path':str(manifest_path),'input_manifest_sha256':sha(manifest_path),'candidate_profile_sha256':sha(profile_path),'simulation_fixture_bandwidth_GB_s':common_bandwidth,'trace_block_size':1,'prefix_encoding':'collision-free per-file exact prefix trie interning across phases, identity=(parent node,token ID); no model extension','cases':results,'passed_cases':sum(r['status']=='passed_mechanism' for r in results),'all_passed':all(r['status']=='passed_mechanism' for r in results),'CPU_wall_seconds':time.perf_counter()-beg,'GPU_hours_used':0,'limitations':['No performance qualification or error target assertion','Natural output lengths here are planned caps; conditional replay must replace with realized measurements','Warmup/barrier/cache-reset phase equivalence not validated by these cold measurement replays','Native GDN/total-HBM limitations remain','Single trace file tested per native run; source snapshots and calibration coverage still required for formal experiment']}
 (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps({'all_passed':summary['all_passed'],'passed_cases':summary['passed_cases'],'cases':len(results),'CPU_wall_seconds':summary['CPU_wall_seconds']}),flush=True)
 if not summary['all_passed']:raise SystemExit(1)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--profile',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.manifest,a.profile,a.output)
