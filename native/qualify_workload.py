"""Exercise native prefix cache, causal agentic input and out-of-range behavior.
Own synthetic fixtures; format reference is recorded in the resulting evidence.
"""
import json,sys
from pathlib import Path
import numpy as np
from dynamo.replay.config import load_engine_args
from dynamo.replay.api import run_trace_replay

def qualify(out):
 out.mkdir(parents=True,exist_ok=True);result={}
 common={'engine_type':'sglang','block_size':1,'num_gpu_blocks':4096,'max_num_seqs':16,'max_num_batched_tokens':8192,'enable_prefix_caching':True,'enable_chunked_prefill':True,'sglang':{'page_size':1,'chunked_prefill_size':8192,'max_prefill_tokens':16384},'planner_profile_data':str(out/'fixed_decode.npz'),'kv_bytes_per_token':65536,'kv_transfer_bandwidth':10.,'kv_transfer_timing_mode':'full_prompt'}
 def run(path,fmt='mooncake',cache=True,concurrency=None):
  return run_trace_replay([str(path)],prefill_engine_args=load_engine_args({**common,'enable_prefix_caching':cache,'worker_type':'prefill'}),decode_engine_args=load_engine_args({**common,'enable_prefix_caching':False,'worker_type':'decode'}),num_prefill_workers=1,num_decode_workers=1,replay_mode='offline',replay_concurrency=concurrency,trace_format=fmt,trace_block_size=1,capture_per_request=True).to_dict()
 prefix=out/'prefix_contract.jsonl';prefix.write_text(''.join(json.dumps({'timestamp':t,'input_length':n,'output_length':4,'hash_ids':list(range(n))})+'\n' for t,n in [(0,128),(1000,192)]))
 for flag in [False,True]:result['prefix_'+str(flag)]=run(prefix,cache=flag)
 header={'schema':'dynamo.agentic_mooncake','version':2,'block_size':1,'hash_id_scope':'global','source':{'format':'project-own-contract-fixture','digest':'two-turn-qualification'}}
 requests=[{'request_id':'turn-a','play_id':'play-contract','session_id':'session-contract','input_length':128,'output_length':4,'hash_ids':list(range(128)),'not_before_ms':0,'dependencies':[]},{'request_id':'turn-b','play_id':'play-contract','session_id':'session-contract','input_length':192,'output_length':4,'hash_ids':list(range(192)),'not_before_ms':0,'dependencies':[{'request_id':'turn-a','trigger':'completion','delay_ms':25,'relation':'sequence'}]}]
 trace=out/'causal_contract.jsonl';trace.write_text(''.join(json.dumps(r)+'\n' for r in [header,*requests]))
 for fmt in ['agentic_mooncake','mooncake']:
  try:result['causal_'+fmt]={'report':run(trace,fmt),'accepted':True}
  except Exception as e:result['causal_'+fmt]={'accepted':False,'error':str(e)}
 # Current release-specific causal inputs: each tested against native PD, not inferred.
 applied=out/'applied_contract.jsonl';applied.write_text(json.dumps({'num_turns':1,'input_prompt_length':128,'assistant_response_length':[4],'tool_call_output_length':[64],'tool_call_latency':[0.025],'final_assistant_response_length':4})+'\n')
 try:result['applied_compute_agentic']={'accepted':True,'report':run(applied,'applied_compute_agentic',concurrency=1)}
 except Exception as e:result['applied_compute_agentic']={'accepted':False,'error':str(e)}
 dynamo=out/'dynamo_contract.jsonl'
 events=[]
 for request_id,received,end,n in [('d-a',0,1,128),('d-b',26,27,192)]:
  events.append({'schema':'dynamo.request.trace.v1','event_type':'request_end','event_time_unix_ms':end,'agent_context':{'session_id':'d-session'},'request':{'request_id':request_id,'output_tokens':4,'request_received_ms':received,'total_time_ms':1,'replay':{'trace_block_size':1,'input_length':n,'input_sequence_hashes':list(range(n))}}})
 dynamo.write_text(''.join(json.dumps(r)+'\n' for r in events))
 try:result['dynamo_agentic']={'accepted':True,'report':run(dynamo,'dynamo',concurrency=None)}
 except Exception as e:result['dynamo_agentic']={'accepted':False,'error':str(e)}
 # Distinct linear prefill endpoints let observations distinguish clamp/extrapolation/failure.
 p=out/'range_contract.npz';np.savez(p,prefill_isl=np.array([128.,512.]),prefill_ttft_ms=np.array([3.,9.]),decode_active_kv_tokens=np.array([1.,4096.]),decode_context_length=np.array([1.,4096.]),decode_itl=np.ones((2,2)))
 range_rows=[]
 for n in [64,128,256,512,768]:
  path=out/f'range-{n}.jsonl';path.write_text(json.dumps({'timestamp':0,'input_length':n,'output_length':4,'hash_ids':list(range(n))})+'\n')
  args=load_engine_args({**common,'planner_profile_data':str(p),'enable_prefix_caching':False})
  try:
   r=run_trace_replay([str(path)],extra_engine_args=args,num_workers=1,replay_mode='offline',trace_block_size=1,capture_per_request=True).to_dict()
   range_rows.append({'input_tokens':n,'in_axis_bounds':128<=n<=512,'summary':r['summary'],'requests':r['per_request']})
  except Exception as e:range_rows.append({'input_tokens':n,'error':str(e)})
 result['range_queries']=range_rows
 off=sorted(result['prefix_False']['per_request'],key=lambda r:r['arrival_time_ms'])
 on=sorted(result['prefix_True']['per_request'],key=lambda r:r['arrival_time_ms'])
 assert off[1]['arrival_time_ms']==1000. and off[1]['reused_input_tokens']==0
 assert on[1]['reused_input_tokens']==128
 applied=result['applied_compute_agentic'];assert applied['accepted']
 turns=sorted(applied['report']['per_request'],key=lambda r:r['turn_index'])
 assert len(turns)==2 and abs(turns[1]['arrival_time_ms']-turns[0]['terminal_time_ms']-25)<1e-7
 assert [r['input_length'] for r in turns]==[128,196]
 assert result['causal_agentic_mooncake']['accepted'] is False
 assert result['dynamo_agentic']['accepted'] is False
 for r,expected in zip(range_rows,[3.,4.,6.,10.,14.]):assert abs(r['summary']['mean_ttft_ms']-expected)<1e-7
 result['checks']={'prefix_P_enabled_D_disabled_verified':True,'applied_completion_plus_25ms_verified':True,'applied_accumulated_length_verified':True,'dynamo_agentic_PD_rejection_verified':True,'agentic_mooncake_PD_rejection_verified':True,'prefill_silent_linear_extrapolation_verified':True}

 result['scope']='native unmodified synthetic fixtures only; no hardware profile or custom serving model'
 result['format_reference']='ai-dynamo/dynamo abc1952924b9e5bccb7ba6141cda097d63f21817 agentic-mooncake.jsonl structure; runtime acceptance tested against installed release, no assumption of version parity'
 (out/'workload_evidence.json').write_text(json.dumps(result,indent=2)+'\n')
 print('prefix',[(f,result['prefix_'+str(f)]['summary']['prefix_cache_reused_ratio']) for f in [False,True]])
 print('agentic',[(f,result['causal_'+f]['accepted']) for f in ['agentic_mooncake','mooncake']])
 print('range',[(r['input_tokens'],r.get('summary',{}).get('mean_ttft_ms'),r.get('error')) for r in range_rows])
if __name__=='__main__':qualify(Path(sys.argv[1]))
