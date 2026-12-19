"""Freeze/verify real-measurement protocol independently of simulator model qualification."""
import argparse,hashlib,json,time
from pathlib import Path
ROOT=Path('/u/jsun20/dynosim_pd')
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def verify(path):
 d=json.loads(Path(path).read_text())
 if d.get('scope')!='real_hardware_measurement' or d.get('status')!='frozen':raise ValueError('Measurement protocol not frozen')
 for name,digest in d['files_sha256'].items():
  if sha(name)!=digest:raise ValueError('Frozen measurement dependency changed: '+name)
 m=json.loads(Path(d['input_manifest']).read_text())
 for x in m['files']:
  if sha(x['file'])!=x['sha256']:raise ValueError('Frozen workload changed: '+x['file'])
 return d

def freeze(target):
 cfg=json.loads((ROOT/'configs/formal_v2.json').read_text());ip=Path(cfg['results_root'])/'inputs/manifest.json';m=json.loads(ip.read_text());pres=json.loads((ROOT/'v2/environment_preservation.json').read_text())
 files=[ROOT/'configs/formal_v2.json',ROOT/'configs/versions.json',ip,ROOT/'v2/environment_preservation.json',ROOT/'v2/client.py',ROOT/'v2/stage_c.sbatch',ROOT/'v2/stage_d.sbatch',ROOT/'v2/managed_shutdown.py',ROOT/'v2/measurement_protocol.py',ROOT/'v2/audit_real_measurement.py',ROOT/'v2/measurement_controller.py',ROOT/'v2/hooks_memory/sitecustomize.py',ROOT/'scripts/qwen_pd_smoke_client.py',ROOT/'scripts/host_memory.py',ROOT/'scripts/fetch_target_model.py']
 base=Path('/u/jsun20/venvs/sglang/lib/python3.12/site-packages/sglang/srt')
 critical={'conn.py':base/'disaggregation/nixl/conn.py','decode.py':base/'disaggregation/decode.py','libplugin_LIBFABRIC.so':Path('/u/jsun20/nixl-install/lib64/plugins/libplugin_LIBFABRIC.so')}
 for name,path in critical.items():
  if sha(path)!=pres['files'][name]:raise ValueError('Preserved serving file changed: '+str(path))
 files+=list(critical.values())
 assert sha(ROOT/'configs/formal_v2.json')==m['config_sha256']
 maximum=0
 for x in m['files']:
  assert sha(x['file'])==x['sha256']
  rows=[json.loads(l) for l in Path(x['file']).read_text().splitlines()];assert len(rows)==x['requests']
  for r in rows:
   n=len(r['input_ids']);maximum=max(maximum,n);assert n+r['output_tokens']<=cfg['context_length'],'Input exceeds service capacity; do not truncate'
 d={'schema_version':1,'scope':'real_hardware_measurement','status':'frozen','created_unix':time.time(),'model':cfg['model'],'revision':cfg['revision'],'input_manifest':str(ip),'config_sha256':m['config_sha256'],'trace_sha256':m['trace_sha256'],'files_sha256':{str(p):sha(p) for p in files},'expected_per_C_repeat':{'configs':8,'measurement_requests':800,'warmup_requests':128},'controlled':'strict128 output IDs, ignore EOS','natural':'normalEOS, max512; capture actual IDs/count/finish_reason, never replace actual length by cap','reset':'HTTP200 flush of each worker before each warmup; records body','barrier':'warmup fully DONE, reset both workers after warmup, then wait>=1second and measure cold' ,'max_prompt_tokens':maximum,'prompt_policy':'complete frozen input_ids; no truncation or length filtering','simulation_profile_status':'not claimed qualified; hardware collection authorized separately, parameter accuracy is a subsequent paired analysis'}
 with Path(target).open('x') as f:f.write(json.dumps(d,indent=2)+'\n')
 verify(target);print(json.dumps({'protocol':str(target),'frozen':True,'max_prompt_tokens':maximum}))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('action',choices=['freeze','verify']);p.add_argument('--protocol',type=Path,required=True);a=p.parse_args();freeze(a.protocol) if a.action=='freeze' else verify(a.protocol)
