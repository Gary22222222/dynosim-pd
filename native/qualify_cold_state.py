"""Native reset equivalence: warmup caches do not survive a fresh measurement replay.
User selected cold KV/state after warmup; simulator has no hardware kernel warmup.
"""
import argparse,hashlib,json,sys
from pathlib import Path
from dynamo.replay.config import load_engine_args
from dynamo.replay.api import run_trace_replay
from qualify_recorded_history import adapt,qualify_report

def run(out):
 out.mkdir(parents=True,exist_ok=False);profile=json.loads(Path('/u/jsun20/dynosim_pd/configs/native_profile.calibrated_candidate.json').read_text());results=[]
 def replay(path,c):
  p={**profile['workers']['prefill'],'worker_type':'prefill','kv_transfer_bandwidth':10.};d={**profile['workers']['decode'],'worker_type':'decode','kv_transfer_bandwidth':10.}
  return run_trace_replay([str(path)],prefill_engine_args=load_engine_args(p),decode_engine_args=load_engine_args(d),num_prefill_workers=1,num_decode_workers=1,replay_mode='offline',replay_concurrency=c,trace_format='mooncake',trace_block_size=1,capture_per_request=True).to_dict()
 for c in [1,4]:
  source=Path(f'/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/inputs/rep0-c{c}-controlled.jsonl');rows=[json.loads(l) for l in source.read_text().splitlines()];folder=out/f'c{c}';folder.mkdir();adapt(rows,folder)
  warm=replay(folder/'warmup.mooncake.jsonl',c);assert warm['summary']['completed_requests']==16
  assert all(r['output_length']==128 for r in warm['per_request'])
  warm_reuse=sum(r['reused_input_tokens'] for r in warm['per_request']);assert warm_reuse>0,'Warmup did not populate reusable cache'
  # Same IDs as warmed input; new native run must be empty despite prior run using them.
  first=json.loads((folder/'warmup.mooncake.jsonl').read_text().splitlines()[0]);first.update(session_id='post-warm-reset-probe',request_id='post-warm-reset-probe',timestamp=0,output_length=8);probe=folder/'probe.jsonl';probe.write_text(json.dumps(first)+'\n')
  cold_probe=replay(probe,1);assert cold_probe['per_request'][0]['reused_input_tokens']==0
  measured=replay(folder/'measurement.mooncake.jsonl',c);checks=qualify_report(measured,rows,c)
  # A repeat with identical inputs is another empty worker lifetime, not cross-run cache reuse.
  again=replay(probe,1);assert again['per_request'][0]['reused_input_tokens']==0
  result={'concurrency':c,'passed':True,'warmup_requests':16,'warmup_reused_tokens':warm_reuse,'post_reset_probe_reused_tokens':0,'next_configuration_probe_reused_tokens':0,'measurement':checks,'native_reset_method':'fresh native runtime/workers per phase/config; no custom cache reset API','warmup_excluded_from_measurement_summary':measured['summary']['completed_requests']==100}
  for name,r in [('warmup',warm),('cold_probe',cold_probe),('measurement',measured),('next_configuration_probe',again)]:(folder/(name+'.report.json')).write_text(json.dumps(r,indent=2)+'\n')
  results.append(result)
 summary={'status':'passed','cache_policy':'cold_after_warmup','scope':'native attention-cache state isolation; native GDN memory is not modeled','cases':results,'barrier_representation':'hardware idle1s lies before measurement origin; native measurement clock starts0 after reset and excludes preparation; no requests admitted during omitted preparation interval','GPU_hours_used':0,'timing_fixture_bandwidth_GB_s':10.}
 (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.output)
