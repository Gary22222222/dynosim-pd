"""Native profile validation and SDK adapter; no custom timing, scheduler or memory model."""
import hashlib,importlib.metadata,json
from pathlib import Path
import numpy as np

VERSIONS={'ai-dynamo':'1.5.1','ai-dynamo-runtime':'1.5.1','aisimulate':'0.12.0'}
FIELDS={'engine_type','block_size','num_gpu_blocks','max_num_seqs','max_num_batched_tokens','enable_prefix_caching','enable_chunked_prefill','sglang','kv_bytes_per_token','kv_transfer_bandwidth','kv_transfer_timing_mode','planner_profile_data'}
NPZ_KEYS={'prefill_isl','prefill_ttft_ms','decode_active_kv_tokens','decode_context_length','decode_itl'}
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()
def validate_npz(path):
 with np.load(path,allow_pickle=False) as z:
  if set(z.files)!=NPZ_KEYS:raise ValueError('Native NPZ requires exactly five documented arrays')
  for key in NPZ_KEYS:
   if z[key].dtype!=np.dtype('float64'):raise ValueError('Native profile arrays must be float64: '+key)
   if not np.isfinite(z[key]).all() or (z[key]<0).any():raise ValueError('Invalid native profile values: '+key)
  for axis in ['prefill_isl','decode_active_kv_tokens','decode_context_length']:
   if z[axis].ndim!=1 or len(z[axis])<2 or not (np.diff(z[axis])>0).all():raise ValueError('Invalid strictly increasing native axis: '+axis)
  if z['prefill_ttft_ms'].shape!=z['prefill_isl'].shape:raise ValueError('Prefill dimensions differ')
  if z['decode_itl'].shape!=(len(z['decode_active_kv_tokens']),len(z['decode_context_length'])):raise ValueError('Decode dimensions differ')
def validate(profile):
 from dynamo.replay.config import load_engine_args
 if profile.get('scope')!='native_unmodified':raise ValueError('Only unmodified native runtime is allowed')
 if profile.get('profile_kind') not in ['native_default','native_npz']:raise ValueError('Unsupported profile kind')
 if profile.get('status')!='reviewed':raise ValueError('Profile is draft, not reviewed')
 if profile.get('versions')!=VERSIONS:raise ValueError('Unexpected pinned versions')
 for name,version in VERSIONS.items():
  if importlib.metadata.version(name)!=version:raise ValueError('Installed version changed: '+name)
 hashes={}
 for role in ['prefill','decode']:
  args=profile['workers'][role]
  if set(args)-FIELDS:raise ValueError('Unsupported/unverified engine fields: '+str(set(args)-FIELDS))
  if args.get('engine_type')!='sglang':raise ValueError('This contract verifies SGLang only')
  path=args.get('planner_profile_data')
  if profile['profile_kind']=='native_npz':
   if not path:raise ValueError('Missing per-role native NPZ')
   validate_npz(path);hashes[str(Path(path).resolve())]=sha(path)
   origin=profile.get('calibration',{}).get(role,{})
   if origin.get('origin')!='independent_hardware_calibration' or not origin.get('source_job_ids') or not origin.get('dimensional_reduction'):raise ValueError('Missing calibration provenance or native reduction assumptions')
  elif path:raise ValueError('Default baseline must not include calibrated NPZ')
  load_engine_args({**args,'worker_type':role})
 return hashes
def run(profile,trace_files,trace_format='mooncake',trace_block_size=1,concurrency=None):
 from dynamo.replay.api import run_trace_replay
 from dynamo.replay.config import load_engine_args
 validate(profile)
 if trace_format not in ['mooncake','applied_compute_agentic']:raise ValueError('Only mooncake and applied_compute_agentic were verified for native PD')
 if trace_format=='applied_compute_agentic' and (concurrency is None or concurrency<1):raise ValueError('Native Applied Compute requires positive replay_concurrency')
 return run_trace_replay(trace_files,prefill_engine_args=load_engine_args({**profile['workers']['prefill'],'worker_type':'prefill'}),decode_engine_args=load_engine_args({**profile['workers']['decode'],'worker_type':'decode'}),num_prefill_workers=1,num_decode_workers=1,replay_mode='offline',trace_format=trace_format,trace_block_size=trace_block_size,replay_concurrency=concurrency,capture_per_request=True).to_dict()
def freeze(path,target,io_evidence):
 profile=json.loads(Path(path).read_text());hashes=validate(profile)
 evidence=json.loads(Path(io_evidence).read_text())
 if evidence.get('versions')!=VERSIONS or set(evidence.get('scenarios',{}))!={'default','npz_fast','npz_slow'}:raise ValueError('Native capability evidence missing')
 if not all(evidence.get('checks',{}).get(k) is True for k in ['completed_output_counts','native_npz_changes_tpot','per_request_tpot_formula','sglang_max_model_len_rejected']):raise ValueError('Native behavioral checks missing')
 for row in evidence['scenarios'].values():
  if row['summary']['completed_requests']!=1:raise ValueError('Native contract smoke incomplete')
 result={'schema_version':1,'scope':'native_unmodified','profile_path':str(Path(path).resolve()),'profile_sha256':sha(path),'files':hashes,'io_evidence_path':str(Path(io_evidence).resolve()),'io_evidence_sha256':sha(io_evidence),'purpose':'native baseline only; not proof of Qwen/GH200 accuracy or full mixed-state memory'}
 with Path(target).open('x') as f:f.write(json.dumps(result,indent=2)+'\n')
