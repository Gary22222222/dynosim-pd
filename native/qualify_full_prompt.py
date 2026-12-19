"""Verify native full-prompt Mooncake sessions; no runtime modifications."""
import argparse,hashlib,importlib.metadata,json
from pathlib import Path
from dynamo.replay.api import run_trace_replay
from dynamo.replay.config import load_engine_args

def run(out):
 out.mkdir(parents=True,exist_ok=True)
 trace=out/'two_turn.jsonl';trace.write_text(''.join(json.dumps(r)+'\n' for r in [dict(session_id='fixed-history-contract',timestamp=0,input_length=128,output_length=128,hash_ids=list(range(128))),dict(session_id='fixed-history-contract',delay=25,input_length=180,output_length=128,hash_ids=list(range(180)))]))
 common={'engine_type':'sglang','block_size':1,'num_gpu_blocks':4096,'max_num_seqs':16,'max_num_batched_tokens':8192,'enable_prefix_caching':True,'enable_chunked_prefill':True,'sglang':{'page_size':1,'chunked_prefill_size':8192,'max_prefill_tokens':16384},'kv_bytes_per_token':65536,'kv_transfer_bandwidth':10.,'kv_transfer_timing_mode':'full_prompt'}
 runs=[]
 for name in ['npz_fast','npz_slow']:
  profile=Path('/work/nvme/bcjw/jsun20/dynosim_pd/native/io_check')/(name+'.npz');args={**common,'planner_profile_data':str(profile)}
  for cap in [None,1,2]:
   report=run_trace_replay([str(trace)],prefill_engine_args=load_engine_args({**args,'worker_type':'prefill'}),decode_engine_args=load_engine_args({**args,'worker_type':'decode','enable_prefix_caching':False}),num_prefill_workers=1,num_decode_workers=1,replay_concurrency=cap,replay_mode='offline',trace_format='mooncake',trace_block_size=1,capture_per_request=True).to_dict()
   rows=sorted(report['per_request'],key=lambda r:r['turn_index'])
   assert len(rows)==2 and [r['input_length'] for r in rows]==[128,180] and [r['output_length'] for r in rows]==[128,128]
   assert abs(rows[1]['arrival_time_ms']-rows[0]['terminal_time_ms']-25)<1e-7
   assert rows[1]['reused_input_tokens']==128
   runs.append({'fixture':name,'concurrency':cap,'profile_sha256':hashlib.sha256(profile.read_bytes()).hexdigest(),'report':report})
 assert runs[3]['report']['per_request'][0]['terminal_time_ms']!=runs[0]['report']['per_request'][0]['terminal_time_ms']
 evidence={'scope':'native SGLang PD synthetic full-prompt session fixture, not hardware accuracy or full SWE-bench suite qualification','versions':{x:importlib.metadata.version(x) for x in ['ai-dynamo','ai-dynamo-runtime','aisimulate']},'trace_sha256':hashlib.sha256(trace.read_bytes()).hexdigest(),'checks':{'full_prompt_preserved':True,'negative_delta_not_required':True,'completion_plus_delay':True,'prefix_identity_reuse':True,'dependency_retimes_with_changed_native_latency':True},'runs':runs}
 (out/'full_prompt_evidence.json').write_text(json.dumps(evidence,indent=2)+'\n')
 print(json.dumps({'checks':evidence['checks'],'runs':len(runs),'versions':evidence['versions']}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();run(a.output)
