"""Validate hardware counts/protocol/capture only; never claims simulator accuracy."""
import argparse,collections,hashlib,json,re
from pathlib import Path

def load(p):return json.loads(Path(p).read_text())
def records(p):return [json.loads(l) for l in Path(p).read_text().splitlines()]
def audit(root,stage,rep,before_cleanup=False):
 protocol=load(root/'source/measurement-protocol.json');input_manifest=load(root/'source/input-manifest.json');input_lookup={x['file']:x['sha256'] for x in input_manifest['files']}
 folders=[p for p in root.iterdir() if p.is_dir() and (re.fullmatch(r'(controlled|natural)_c(1|2|4|8)',p.name) if stage=='C' else re.fullmatch(r'holdout[012]',p.name))]
 assert len(folders)==(8 if stage=='C' else 3),'Incomplete configuration set'
 configs=[];paired=[]
 for folder in sorted(folders):
  manifest=load(folder/'manifest.json');assert manifest['status']=='complete';path=Path(manifest['input']);assert hashlib.sha256(path.read_bytes()).hexdigest()==input_lookup[str(path)]
  source=records(path);expected={r['rid']:r for r in source};assert len(expected)==len(source)
  assert manifest['config_sha256']==protocol['config_sha256'] and manifest['trace_sha256']==protocol['trace_sha256']
  assert load(folder/'protocol.json')['success'];rows={};natural_lengths=[]
  for phase in ['warmup','measurement']:
   actual=records(folder/(phase+'.requests.jsonl'));wanted={r['rid']:r for r in source if r['phase']==phase};assert len(actual)==len(wanted)
   assert len({r['rid'] for r in actual})==len(actual) and {r['rid'] for r in actual}==set(wanted)
   for r in actual:
    original=wanted[r['rid']];n=len(r['output_ids']);meta=r['server_meta'];assert r['success'] and not r['error'];assert n==r['completion_tokens']==meta['completion_tokens']
    assert meta['prompt_tokens']==len(original['input_ids'])==r['input_tokens'];assert r['input_sha256']==original['input_sha256']
    assert r['config_sha256']==protocol['config_sha256'] and r['trace_sha256']==protocol['trace_sha256'];assert r['session_id']==original['session_id'] and r['turn']==original['turn']
    assert meta.get('id') in [None,r['rid']];assert r['finish_reason'] is not None
    if original['ignore_eos']:assert n==128
    else:assert 1<=n<=512
    assert sum(x['new_tokens'] for x in r['token_events'])==n and r['token_events'][-1]['cumulative_tokens']==n
    assert r['start_ns']<=r['first_token_ns']<=r['last_token_ns']<=r['end_ns']
    if n>1:assert abs(r['tpot_ms']-(r['last_token_ns']-r['first_token_ns'])/1e6/(n-1))<1e-6
    else:assert r['tpot_ms'] is None
    rows[r['rid']]=r
    if phase=='measurement':
     paired.append({'rid':r['rid'],'session_id':r['session_id'],'turn':r['turn'],'track':r['track'],'rep':r.get('rep'),'concurrency':manifest['concurrency'],'input_tokens':len(original['input_ids']),'input_sha256':original['input_sha256'],'actual_output_tokens':n,'finish_reason':r['finish_reason'],'hit_output_cap':r['hit_output_cap'],'output_ids_sha256':hashlib.sha256(json.dumps(r['output_ids'],separators=(',',':')).encode()).hexdigest(),'source_input':str(path),'config_sha256':r['config_sha256'],'trace_sha256':r['trace_sha256']})
     if not original['ignore_eos']:natural_lengths.append(n)
  assert manifest['warmup_to_measurement_barrier_ms']>=1000
  assert manifest['measurement_cache_policy']=='cold_after_warmup'
  warm=list(r for r in rows.values() if r['phase']=='warmup');measure=list(r for r in rows.values() if r['phase']=='measurement');assert min(r['start_ns'] for r in measure)-max(r['end_ns'] for r in warm)>=1_000_000_000
  for phase in ['warmup','measurement']:
   grouped=collections.defaultdict(list)
   for r in rows.values():
    if r['phase']==phase:grouped[r['session_id']].append(r)
   for turns in grouped.values():
    turns.sort(key=lambda r:r['turn'])
    for prev,nxt in zip(turns,turns[1:]):assert nxt['start_ns']>=prev['end_ns']+expected[nxt['rid']].get('tool_delay_ms',0)*1_000_000
  for port in [30000,30001]:
   assert (folder/f'{port}-flush.txt').read_text().startswith('200\nCache flushed.')
   assert (folder/f'{port}-after-warmup-flush.txt').read_text().startswith('200\nCache flushed.')
   text=(folder/f'{port}-get_server_info.txt').read_text();assert text.startswith('200\n');info=json.loads(text.split('\n',1)[1])
   if port==30000:assert not info['disable_radix_cache']
   else:assert not info.get('disaggregation_decode_enable_radix_cache',False)
  configs.append({'configuration':folder.name,'measurement_requests':len(measure),'warmup_requests':len(warm),'natural_actual_lengths':natural_lengths,'natural_cap_fraction':sum(x==512 for x in natural_lengths)/len(natural_lengths) if natural_lengths else None})
 roles=set()
 for path in (root/'memory').glob('memory-*.jsonl'):
  found=False
  for line in path.open():
   r=json.loads(line);assert 'allocator' in r and 'pool_capacities' in r and 'occupancy' in r;roles.add(r['scenario']['role']);found=True
  assert found
 assert roles=={'prefill','decode'};assert (root/'gpu-memory.csv').stat().st_size>200 and (root/'host-rss.jsonl').stat().st_size>100
 for role in ['prefill','decode']:
  log=(root/f'{role}.log').read_text(errors='replace')
  assert not re.search(r'CUDA out of memory|OutOfMemoryError|NIXL_ERR_BACKEND|Scheduler hit an exception|Traceback \(most recent call last\)',log),'Fatal service log: '+role
 shutdown=[]
 if not before_cleanup:
  assert (root/'pipeline_exit_code.txt').read_text().strip()=='0'
  for role in ['prefill','decode','router','host_sampler','gpu_sampler']:
   d=load(root/f'shutdown-{role}.json');assert not d['surviving_live_pids'];assert d.get('exit_classification') in ['normal_exit','terminated_by_requested_SIGTERM','library_self_sigkill_after_drain; not proof of full resource release'];shutdown.append({'role':role,'classification':d['exit_classification'],'shell_wait_exit_status':d['shell_wait_exit_status']})
 result={'scope':'real measurement protocol/counts/capture; not simulation accuracy','stage':stage,'rep':rep,'complete':True,'protocols_verified':True,'counts_verified':True,'cache_reset_verified':True,'memory_verified':True,'logs_verified':True,'memory_verification_scope':'observation files/allocator/cache capacities/RSS present; not complete simulator memory qualification','before_cleanup':before_cleanup,'root':str(root),'configs':configs,'measurement_requests':len(paired),'shutdown':shutdown,'cxi_release_proven':False}
 (root/'actual_output_lengths.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in paired));return result
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--stage',choices=['C','D'],required=True);p.add_argument('--rep',type=int,default=0);p.add_argument('--output',type=Path,required=True);p.add_argument('--before-cleanup',action='store_true');a=p.parse_args()
 try:d=audit(a.root,a.stage,a.rep,a.before_cleanup)
 except Exception as e:
  a.output.write_text(json.dumps({'complete':False,'error':repr(e)},indent=2)+'\n');raise
 a.output.write_text(json.dumps(d,indent=2)+'\n')
