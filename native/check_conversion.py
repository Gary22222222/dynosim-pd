"""Native candidate consumption and independent holdout audit; no custom predictor."""
import argparse,hashlib,json,sys
from pathlib import Path
import numpy as np
from dynamo.replay.config import load_engine_args
from dynamo.replay.api import run_trace_replay
from dynamo.planner.monitoring.perf_metrics import _convert_prefill_profiling,_convert_decode_profiling
from dynamo.planner.core.perf_model import PrefillRegressionModel,DecodeRegressionModel
from native_profile import validate_npz

def run(directory,holdout):
 manifest=json.loads((directory/'conversion_manifest.json').read_text())
 assert hashlib.sha256((directory/'perf_data.npz').read_bytes()).hexdigest()==manifest['output_sha256']
 validate_npz(directory/'perf_data.npz')
 rawpf=_convert_prefill_profiling(str(directory));rawdf=_convert_decode_profiling(str(directory))
 pm=PrefillRegressionModel(max_num_fpm_samples=len(rawpf)+10,min_observations=1);pm.load_benchmark_fpms(rawpf);assert pm._ensure_fitted()
 dm=DecodeRegressionModel(max_num_fpm_samples=len(rawdf)+10,min_observations=1);dm.load_benchmark_fpms(rawdf);assert dm._ensure_fitted()
 # Holdout group extraction is measurement aggregation only; native predictors are unmodified.
 sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'v2'))
 from build_engine_profile import build
 held=build(holdout/'forward');results=[]
 for r in held['shape_holdout_points']:
  b,new,ctx=r['features'];real=r['wall_ms']
  predicted=pm._predict_wall_time(new)*1000 if r['kind']=='prefill' else dm._predict_2d(b,ctx)*1000
  results.append({'kind':r['kind'],'features':r['features'],'measured_wall_ms':real,'native_regression_ms':predicted,'signed_error_pct':100*(predicted-real)/real,'ape_pct':100*abs(predicted-real)/real,'evaluation_scope':'native regression behind converter, not native replay end-to-end or NPZ interpolation accuracy'})
 trace=directory/'consumption_trace.jsonl';trace.write_text(json.dumps({'timestamp':0,'input_length':512,'output_length':4,'hash_ids':list(range(512))})+'\n')
 common={'engine_type':'sglang','block_size':1,'num_gpu_blocks':4096,'max_num_seqs':16,'max_num_batched_tokens':8192,'enable_prefix_caching':True,'enable_chunked_prefill':True,'sglang':{'page_size':1,'chunked_prefill_size':8192,'max_prefill_tokens':16384},'planner_profile_data':str(directory/'perf_data.npz'),'kv_bytes_per_token':65536,'kv_transfer_bandwidth':10.,'kv_transfer_timing_mode':'full_prompt'}
 report=run_trace_replay([str(trace)],prefill_engine_args=load_engine_args({**common,'worker_type':'prefill'}),decode_engine_args=load_engine_args({**common,'enable_prefix_caching':False,'worker_type':'decode'}),num_prefill_workers=1,num_decode_workers=1,replay_concurrency=1,replay_mode='offline',trace_block_size=1,capture_per_request=True).to_dict()
 assert report['summary']['completed_requests']==1 and report['summary']['total_output_tokens']==4
 row=report['per_request'][0];tpot=(row['last_token_ms']-row['first_token_ms'])/(row['output_length']-1);assert abs(tpot-report['summary']['mean_tpot_ms'])<1e-8
 with np.load(directory/'perf_data.npz') as z:
  kv,ctx=np.meshgrid(z['decode_active_kv_tokens'],z['decode_context_length'],indexing='ij');bs=np.maximum(1,kv/ctx)
  train=json.loads((directory/'decode_raw_data.json').read_text());measured_kv=np.array(train['x_kv_usage'])*train['max_kv_tokens'];measured_b=measured_kv/np.array(train['y_context_length'])
  # Audit only: count points outside marginal measured bounds. This is not a hull/coverage proof.
  outside=(kv<min(measured_kv))|(kv>max(measured_kv))|(ctx<min(train['y_context_length']))|(ctx>max(train['y_context_length']))|(bs<min(measured_b))|(bs>max(measured_b))
  grid={'native_grid_points':int(kv.size),'outside_measured_marginal_bounds':int(outside.sum()),'note':'remaining points still not guaranteed inside measured joint support; no extrapolated value relabelled measured'}
 evidence={'status':'format_and_native_consumption_passed_performance_not_qualified','profile_sha256':manifest['output_sha256'],'native_consumption':report,'smoke_configuration':{'kv_transfer_bandwidth':10.,'origin':'synthetic consumption fixture; not B calibration'},'native_loader_round_trip_passed':True,'holdout_source_job_id':holdout.name.split('_')[-1],'holdout_results':results,'holdout_incomplete':held['incomplete_shapes'],'decode_grid_coverage':grid,'qualified_for_validation':False,'remaining':['native grid interpolation/query-range audit','prefill query versus actual first-token boundary','aggregated-to-P/D role transferability','B scalar bandwidth uncalibrated','GDN state and detailed memory unsupported in current verified native output']}
 (directory/'qualification.json').write_text(json.dumps(evidence,indent=2)+'\n')
 print(json.dumps({'native_completed_requests':report['summary']['completed_requests'],'holdout_points':len(results),'prefill_ape':[round(r['ape_pct'],2) for r in results if r['kind']=='prefill'],'decode_grid':grid}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--directory',type=Path,required=True);p.add_argument('--holdout',type=Path,required=True);a=p.parse_args();run(a.directory,a.holdout)
