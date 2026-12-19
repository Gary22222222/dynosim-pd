"""Adapt independent hardware observations to installed native converter formats.
No simulator extension and no project-defined regression/interpolation is implemented.
See docs/NATIVE_CONVERSION_REQUIREMENTS_ZH.md before use.
"""
import argparse,collections,hashlib,importlib,inspect,json,statistics,sys
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'v2'))
from capacity import extract_limits,check
from native_profile import validate_npz

def sha(p):
 h=hashlib.sha256()
 with Path(p).open('rb') as f:
  for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
 return h.hexdigest()
def read(p):
 with p.open() as f:
  for line in f:yield json.loads(line)
def convert(a,bases,out):
 from dynamo.mocker.utils.planner_profiler_perf_data_converter import convert_profile_results_to_npz
 from dynamo.planner.monitoring.perf_metrics import _convert_prefill_profiling,_convert_decode_profiling
 out.mkdir(parents=True,exist_ok=False)
 limits=extract_limits(json.loads((a/'server-info.json').read_text()));capacity=limits['attention_tokens']
 groups=collections.defaultdict(lambda:collections.defaultdict(list));excluded=collections.Counter();hashes={}
 for p in sorted((a/'forward').glob('*.jsonl')):
  hashes[str(p)]=sha(p)
  for r in read(p):
   scenario=r['scenario'];q=scenario.get('requested',{});phase=scenario.get('phase')
   if phase not in ['warmup','measurement']:excluded['non_sample_phase']+=1;continue
   if q.get('split')!='calibration':excluded['heldout_not_fitted']+=1;continue
   if r.get('error'):excluded['forward_error']+=1;continue
   if not check(q,limits)['feasible_lower_bound']:excluded['requested_shape_capacity_infeasible']+=1;continue
   batch=r['batch_size'];extend=r.get('extend_seq_lens') or [];prefix=r.get('prefix_lens') or [];seq=r.get('seq_lens') or []
   if q['kind']=='prefill':
    if not (extend and q['batch']==1 and q.get('prefix',0)==0 and batch==1 and sum(prefix)==0):excluded['outside_prefill_batch1_prefix0_slice']+=1;continue
    key=('prefill',batch,sum(extend),sum(prefix))
   else:
    if extend:excluded['decode_setup_prefill_not_fitted']+=1;continue
    if len(seq)!=batch or batch<1:raise ValueError('Decode shape mismatch')
    key=('decode',batch,0,sum(seq))
   if not np.isfinite(r['forward_wall_ms']) or r['forward_wall_ms']<=0:raise ValueError('Invalid measured forward duration')
   groups[key][phase].append(r)
 used=[];incomplete=[]
 for key,phases in sorted(groups.items()):
  warm=phases['warmup'];measured=phases['measurement']
  row={'kind':key[0],'batch':key[1],'new_tokens':key[2],'context_sum':key[3],'warmup':len(warm),'measurements':len(measured)}
  if len(warm)<10 or len(measured)<30:incomplete.append(row);continue
  row.update(wall_ms=statistics.median(r['forward_wall_ms'] for r in measured),wall_mean_ms=statistics.mean(r['forward_wall_ms'] for r in measured),cuda_median_ms=statistics.median(r['forward_cuda_ms'] for r in measured))
  used.append(row)
 pre=[r for r in used if r['kind']=='prefill'];dec=[r for r in used if r['kind']=='decode']
 if len(pre)<2 or len(dec)<3:raise ValueError('Insufficient independent profile support')
 pre.sort(key=lambda x:x['new_tokens']);dec.sort(key=lambda x:(x['batch'],x['context_sum']))
 # JSON is an officially supported raw-profile input. All durations are ms here.
 (out/'prefill_raw_data.json').write_text(json.dumps({'prefill_isl':[r['new_tokens'] for r in pre],'prefill_ttft':[r['wall_ms'] for r in pre]},indent=2)+'\n')
 (out/'decode_raw_data.json').write_text(json.dumps({'x_kv_usage':[r['context_sum']/capacity for r in dec],'y_context_length':[r['context_sum']/r['batch'] for r in dec],'z_itl':[r['wall_ms'] for r in dec],'max_kv_tokens':capacity},indent=2)+'\n')
 # Verify native loader reconstructs both axes and converts ms -> seconds exactly.
 pf=_convert_prefill_profiling(str(out));df=_convert_decode_profiling(str(out))
 for row,fpm in zip(pre,pf):
  assert fpm.scheduled_requests.sum_prefill_tokens==row['new_tokens']
  assert abs(fpm.wall_time*1000-row['wall_ms'])<1e-8
 for row,fpm in zip(dec,df):
  assert fpm.scheduled_requests.num_decode_requests==row['batch']
  assert fpm.scheduled_requests.sum_decode_kv_tokens==row['context_sum']
  assert abs(fpm.wall_time*1000-row['wall_ms'])<1e-8
 convert_profile_results_to_npz(out,out/'perf_data.npz',resolution=100)
 validate_npz(out/'perf_data.npz')
 bmeta={}
 for base in bases:
  job=base.name.split('_')[-1];roles={}
  for p in sorted((base/'memory').glob('*.jsonl')):
   hashes[str(p)]=sha(p);r=next(read(p));roles[r['scenario']['role']]={'pool_capacities':r['pool_capacities'],'origin':'measured capacity only; not a total HBM prediction'}
  # Per-room attention descriptors vs enqueue indices. No bandwidth fitting.
  rooms=collections.defaultdict(lambda:collections.Counter())
  for p in sorted((base/'transfer').glob('*.jsonl')):
   hashes[str(p)]=sha(p)
   for r in read(p):
    if r['event']=='enqueue':rooms[str(r['room'])]['indices']+=r['kv_indices']
    elif r['event']=='submit' and r['kind']=='attention_or_other_state' and r.get('bytes') is not None:rooms[str(r['notif']).split('_')[0]]['bytes']+=r['bytes']
  ratios=collections.Counter(round(r['bytes']/r['indices'],8) for r in rooms.values() if r['indices'] and r['bytes'])
  bmeta[job]={'roles':roles,'attention_bytes_per_index_ratio_counts':dict(ratios),'room_ratio_scope':'summed attention descriptor bytes / summed enqueued indices, positive pairs only; verify index corresponds to page=1 tokens','zero_or_unmatched_rooms':sum(not(r['indices'] and r['bytes']) for r in rooms.values()),'kv_transfer_bandwidth':None,'bandwidth_status':'not convertible from observed polling/room spans without service-time assumptions; left uncalibrated','recurrent_state':'observed separately, intentionally not encoded as uniform KV bytes/token'}
 sources={}
 for name in ['dynamo.mocker.utils.planner_profiler_perf_data_converter','dynamo.planner.monitoring.perf_metrics','dynamo.planner.core.perf_model.prefill','dynamo.planner.core.perf_model.decode']:
  p=Path(inspect.getfile(importlib.import_module(name)));sources[name]={'path':str(p),'sha256':sha(p)}
 with np.load(out/'perf_data.npz') as z:
  grid_stats={k:{'shape':list(z[k].shape),'min':float(z[k].min()),'max':float(z[k].max())} for k in z.files}
 manifest={'status':'converted_candidate_not_qualified','scope':'native_unmodified','origin':'independent_hardware_calibration','source_job_ids':[a.name.split('_')[-1]],'source_role':'aggregated; not independent per-P/D timing calibration','requirements_path':str(Path(__file__).resolve().parents[1]/'docs/NATIVE_CONVERSION_REQUIREMENTS_ZH.md'),'raw_source_sha256':hashes,'native_converter_sources':sources,'timing_field':'forward_wall_ms','aggregation':'per actual shape median; mean and CUDA median retained for audit','included_shapes':used,'incomplete_shapes_not_used':incomplete,'excluded_forward_events':dict(excluded),'prefill_slice':'requested and actual batch1, requested/actual prefix0; training split only','attention_capacity_for_raw_decode_normalization':capacity,'native_loader_round_trip_passed':True,'output_arrays':grid_stats,'output_sha256':sha(out/'perf_data.npz'),'B_metadata':bmeta,'qualified_for_validation':False,'limitations':['Native regression evaluates unmeasured rectangular grid locations including extrapolation; not 100x100 hardware measurements','Prefill loses batch/prefix dimensions; selected slice only','Native decode grid includes zero total KV and context1; deployment coverage must be audited separately','Actual runtime query ranges and interpolation endpoints not yet audited','Prefill/first-token native boundary and reuse across P/D require paired validation','B polling span is not isolated link bandwidth','No GDN state or detailed HBM prediction']}
 (out/'conversion_manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
 print(json.dumps({'prefill_points':len(pre),'decode_points':len(dec),'incomplete':len(incomplete),'candidate':str(out/'perf_data.npz'),'B':bmeta}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--a',type=Path,required=True);p.add_argument('--b',nargs='+',type=Path,default=[]);p.add_argument('--output',type=Path,required=True);args=p.parse_args();convert(args.a,args.b,args.output)
