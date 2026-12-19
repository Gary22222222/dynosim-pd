"""Empirical native-axis/boundary qualification, using synthetic contract fixtures only."""
import json,sys
from pathlib import Path
import numpy as np
from dynamo.replay.api import run_trace_replay
from dynamo.replay.config import load_engine_args

def qualify(out):
 out.mkdir(parents=True,exist_ok=True);results=[]
 for kind in ['total_kv_axis','mean_context_axis','fixed_decode']:
  x=np.array([0.,4096.]);y=np.array([1.,4096.])
  values=np.repeat((10+x/10)[:,None],2,axis=1) if kind=='total_kv_axis' else np.repeat((20+y/10)[None,:],2,axis=0) if kind=='mean_context_axis' else np.ones((2,2))
  path=out/f'{kind}.npz';np.savez(path,prefill_isl=np.array([1.,4096.]),prefill_ttft_ms=np.array([3.,3.]),decode_active_kv_tokens=x,decode_context_length=y,decode_itl=values)
  for topology in ['aggregated','disaggregated']:
   for concurrency in [1,2]:
    trace=out/f'{kind}-{topology}-{concurrency}.jsonl'
    trace.write_text(''.join(json.dumps({'timestamp':0,'input_length':128,'output_length':4,'hash_ids':list(range(128+1000*j,256+1000*j))})+'\n' for j in range(concurrency)))
    common={'engine_type':'sglang','block_size':1,'num_gpu_blocks':4096,'max_num_seqs':16,'max_num_batched_tokens':8192,'enable_prefix_caching':False,'enable_chunked_prefill':True,'sglang':{'page_size':1,'chunked_prefill_size':8192,'max_prefill_tokens':16384},'planner_profile_data':str(path),'kv_bytes_per_token':65536,'kv_transfer_bandwidth':10.,'kv_transfer_timing_mode':'full_prompt'}
    kwargs={'extra_engine_args':load_engine_args(common),'num_workers':1} if topology=='aggregated' else {'prefill_engine_args':load_engine_args({**common,'worker_type':'prefill'}),'decode_engine_args':load_engine_args({**common,'worker_type':'decode'}),'num_prefill_workers':1,'num_decode_workers':1}
    r=run_trace_replay([str(trace)],**kwargs,replay_mode='offline',trace_block_size=1,replay_concurrency=concurrency,capture_per_request=True).to_dict()
    assert r['summary']['completed_requests']==concurrency
    results.append({'kind':kind,'topology':topology,'concurrency':concurrency,'summary':r['summary'],'requests':r['per_request']})
    print(kind,topology,concurrency,'ttft',r['summary']['mean_ttft_ms'],'tpot',r['summary']['mean_tpot_ms'],flush=True)
 lookup={(r['kind'],r['topology'],r['concurrency']):r for r in results}
 for topology in ['aggregated','disaggregated']:
  for c,expected in [(1,23.),(2,36.)]:assert abs(lookup[('total_kv_axis',topology,c)]['summary']['mean_tpot_ms']-expected)<1e-7
  for c in [1,2]:assert abs(lookup[('mean_context_axis',topology,c)]['summary']['mean_tpot_ms']-33.)<1e-7
 assert abs(lookup[('fixed_decode','aggregated',1)]['summary']['mean_ttft_ms']-4.)<1e-7
 assert abs(lookup[('fixed_decode','disaggregated',1)]['summary']['mean_ttft_ms']-5.8388608)<1e-7
 (out/'runtime_axis_evidence.json').write_text(json.dumps({'scope':'unmodified native SDK; synthetic fixtures, not hardware timing','results':results},indent=2)+'\n')
if __name__=='__main__':qualify(Path(sys.argv[1]))
