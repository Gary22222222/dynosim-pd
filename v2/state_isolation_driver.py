"""Hardware cache/phase qualification using unchanged complete frozen prompts."""
import argparse,asyncio,hashlib,json,time
from pathlib import Path
from types import SimpleNamespace
import aiohttp
from client import request,main as measure
from isolation_log_parser import parse_log

def phase_audit(folder):
 m=json.loads((folder/'manifest.json').read_text());assert m['status']=='complete' and m['measurement_cache_policy']=='cold_after_warmup'
 warm=[json.loads(l) for l in (folder/'warmup.requests.jsonl').read_text().splitlines()];actual=[json.loads(l) for l in (folder/'measurement.requests.jsonl').read_text().splitlines()]
 assert len(warm)==16 and len(actual)==100 and all(r['success'] and len(r['output_ids'])==r['completion_tokens']==r['server_meta']['completion_tokens']==128 for r in warm+actual)
 events=[json.loads(l) for l in (folder/'state_transitions.jsonl').read_text().splitlines()]
 def one(event,phase=None):
  xs=[r for r in events if r['event']==event and (phase is None or r.get('phase')==phase)];assert len(xs)==1;return xs[0]
 drain=one('phase_drained','warmup');assert drain['active_requests']==drain['active_sessions']==0
 reset_start=one('post_warmup_reset_start');reset_end=one('post_warmup_reset_complete');barrier=one('barrier_enter');release=one('barrier_release');start=one('phase_start','measurement')
 assert max(r['end_ns'] for r in warm)<=drain['time_ns']<=reset_start['time_ns']<=reset_end['time_ns']<=barrier['time_ns']<release['time_ns']<=start['time_ns']<=min(r['start_ns'] for r in actual)
 assert release['time_ns']-barrier['time_ns']>=1_000_000_000
 reset=[r for r in events if r['event']=='cache_reset_response' and r.get('reason')=='cold_measurement_after_warmup'];assert len(reset)==2 and all(r['status']==200 and r['body'].startswith('Cache flushed.') for r in reset)
 assert all(not(r['start_ns']<reset_end['time_ns'] and r['end_ns']>reset_start['time_ns']) for r in warm+actual)
 return {'passed':True,'warmup_requests':16,'measurement_requests':100,'all_counts_128':True,'post_warmup_worker_resets':2,'warmup_inflight_at_reset':0,'barrier_ms':(release['time_ns']-barrier['time_ns'])/1e6,'first_measurement_after_reset':True,'phase_overlap':False,'measurement_cache_policy':'cold_after_warmup'}

async def run(root):
 out=root/'state_isolation';out.mkdir(exist_ok=False);sentinels=[];cases=[]
 async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=600)) as session:
  async def flush(label):
   evidence=[]
   for port in [30000,30001]:
    beg=time.perf_counter_ns()
    async with session.post(f'http://127.0.0.1:{port}/flush_cache?timeout=30') as response:
     text=await response.text();assert response.status==200 and text.startswith('Cache flushed.')
     evidence.append({'port':port,'status':response.status,'body':text,'start_ns':beg,'end_ns':time.perf_counter_ns()})
   (out/(label+'.json')).write_text(json.dumps(evidence,indent=2)+'\n')
  for concurrency in [1,4]:
   source=Path(f'/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/inputs/rep0-c{concurrency}-controlled.jsonl');rows=[json.loads(l) for l in source.read_text().splitlines()];base=dict(next(r for r in rows if r['phase']=='warmup'));base.update(output_tokens=8,ignore_eos=True,kind='cache_isolation_sentinel_not_measurement')
   await flush(f'c{concurrency}-sentinel-initial-reset')
   for tag in ['cold_before','hot_repeat']:
    r=await request(session,'http://127.0.0.1:30002',{**base,'rid':f'isolation-c{concurrency}-{tag}'})
    assert r['success'];r['case']=concurrency;r['sentinel_tag']=tag;sentinels.append(r)
   await flush(f'c{concurrency}-sentinel-verified-reset')
   r=await request(session,'http://127.0.0.1:30002',{**base,'rid':f'isolation-c{concurrency}-cold_after'})
   assert r['success'];r['case']=concurrency;r['sentinel_tag']='cold_after';sentinels.append(r)
   (out/'sentinel_requests.jsonl').write_text(''.join(json.dumps(x)+'\n' for x in sentinels))
   await flush(f'c{concurrency}-remove-sentinels')
   args=SimpleNamespace(input=source,output=out/f'c{concurrency}',concurrency=concurrency,input_manifest=Path('/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/inputs/manifest.json'),url='http://127.0.0.1:30002')
   await measure(args);cases.append({'concurrency':concurrency,**phase_audit(args.output)});print('phase isolation verified c'+str(concurrency),flush=True)
 # P-side cached_input_len is joined through D-side bootstrap_room, not D cached_tokens.
 await asyncio.sleep(.5)
 pstats,_,_=parse_log(root/'prefill.log');dstats,_,_=parse_log(root/'decode.log');byroom={r['bootstrap_room']:r for r in pstats.values() if r.get('bootstrap_room')}
 cache=[]
 for concurrency in [1,4]:
  before=next(x for x in sentinels if x['case']==concurrency and x['sentinel_tag']=='cold_before')
  after=next(x for x in sentinels if x['case']==concurrency and x['sentinel_tag']=='cold_after')
  assert before['output_ids']==after['output_ids'],'Cold-reset output identity mismatch; investigate state leakage or nondeterminism'
 for s in sentinels:
  d=dstats[s['rid']];p=byroom[d['bootstrap_room']];cached=p['cached_input_len'];expected=s['sentinel_tag']=='hot_repeat'
  assert cached>0 if expected else cached==0
  cache.append({'rid':s['rid'],'case':s['case'],'tag':s['sentinel_tag'],'P_cached_tokens':cached,'cold_output_identity_verified':True,'D_cached_tokens':s['server_meta'].get('cached_tokens'),'bootstrap_room':d['bootstrap_room'],'passed':True})
 summary={'status':'passed','scope':'hardware state isolation and exact formal cold-cache client path, not performance repeat','cases':cases,'cache_sentinels':cache,'complete_prompts_unchanged':True,'formal_repetition':False,'note':'HTTP200 is issued only for fully-idle cache pool reset; hot->cold sentinel verifies prefix state reset behavior. Detailed GDN cell values are not separately observable.'}
 (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary),flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--result-dir',type=Path,required=True);a=p.parse_args();asyncio.run(run(a.result_dir))
