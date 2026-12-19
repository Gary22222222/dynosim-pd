"""Exercise installed, unmodified Dynamo replay SDK. Synthetic contract fixtures only."""
import hashlib,importlib.metadata,inspect,json,sys
from pathlib import Path
import numpy as np
from dynamo.replay.api import run_trace_replay
from dynamo.replay.config import load_engine_args

def verify(out):
 out.mkdir(parents=True,exist_ok=True)
 trace=out/'contract_trace.jsonl'
 trace.write_text(json.dumps({'timestamp':0,'input_length':128,'output_length':4,'hash_ids':list(range(128))})+'\n')
 args={'engine_type':'sglang','block_size':1,'num_gpu_blocks':4096,'max_num_seqs':16,'max_num_batched_tokens':8192,'enable_prefix_caching':True,'enable_chunked_prefill':True,'sglang':{'page_size':1,'chunked_prefill_size':8192,'max_prefill_tokens':16384},'kv_bytes_per_token':65536,'kv_transfer_bandwidth':10.0,'kv_transfer_timing_mode':'full_prompt'}
 evidence={'scope':'synthetic API contract only; not Qwen/GH200 performance','versions':{n:importlib.metadata.version(n) for n in ['ai-dynamo','ai-dynamo-runtime','aisimulate']},'sdk_signature':str(inspect.signature(run_trace_replay)),'scenarios':{}}
 for name,profile in [('default',None),('npz_fast',1.),('npz_slow',5.)]:
  common=dict(args)
  if profile is not None:
   path=out/f'{name}.npz'
   np.savez(path,prefill_isl=np.array([1.,32768.]),prefill_ttft_ms=np.array([3.,3.]),decode_active_kv_tokens=np.array([1.,65536.]),decode_context_length=np.array([1.,32768.]),decode_itl=np.full((2,2),profile))
   common['planner_profile_data']=str(path)
  p=load_engine_args({**common,'worker_type':'prefill'})
  d=load_engine_args({**common,'enable_prefix_caching':False,'worker_type':'decode'})
  report=run_trace_replay([str(trace)],prefill_engine_args=p,decode_engine_args=d,num_prefill_workers=1,num_decode_workers=1,replay_concurrency=1,replay_mode='offline',trace_block_size=1,capture_per_request=True)
  value=report.to_dict();(out/f'{name}.json').write_text(json.dumps(value,indent=2)+'\n')
  evidence['scenarios'][name]={'summary':value['summary'],'per_request':value['per_request'],'coverage':value['coverage'],'accepted_engine_args':common}
 for name in ['npz_fast','npz_slow']:
  summary=evidence['scenarios'][name]['summary']
  expected=1. if name=='npz_fast' else 5.
  assert summary['completed_requests']==1 and summary['total_output_tokens']==4
  assert abs(summary['mean_tpot_ms']-expected)<1e-8
  row=evidence['scenarios'][name]['per_request'][0]
  assert abs((row['last_token_ms']-row['first_token_ms'])/(row['output_length']-1)-expected)<1e-8
 try:
  load_engine_args({**args,'max_model_len':32768})
 except Exception as exc:evidence['rejected_sglang_max_model_len']=str(exc)
 else:raise AssertionError('SGLang max_model_len behavior changed; re-audit contract')
 evidence['checks']={'completed_output_counts':True,'native_npz_changes_tpot':True,'per_request_tpot_formula':True,'sglang_max_model_len_rejected':True}
 evidence['source_hashes']={str(Path(inspect.getfile(run_trace_replay))):hashlib.sha256(Path(inspect.getfile(run_trace_replay)).read_bytes()).hexdigest()}
 (out/'io_evidence.json').write_text(json.dumps(evidence,indent=2)+'\n')
 print(json.dumps(evidence,indent=2))
if __name__=='__main__':verify(Path(sys.argv[1]))
