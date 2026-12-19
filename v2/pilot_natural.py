"""Natural-EOS pilot of40 distinct recorded issue/turn inputs; not formal timing data."""
import argparse,asyncio,hashlib,json,time
from pathlib import Path
from types import SimpleNamespace
import aiohttp
from client import phase
async def run(out):
 out.mkdir(parents=True,exist_ok=False)
 source=Path('/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2/inputs/rep0-c4-natural.jsonl');rows=[json.loads(l) for l in source.read_text().splitlines()]
 selected=[];seen=set()
 for r in rows:
  if r['phase']=='measurement' and (r['issue'],r['trace_turn']) not in seen:seen.add((r['issue'],r['trace_turn']));selected.append(dict(r))
 assert len(selected)==40
 warm=[dict(r) for r in rows if r['phase']=='warmup'][:8]
 spec={'scope':'natural EOS length pilot, not formal warmed timing comparison','source':str(source),'source_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),'sampling':{'temperature':0,'ignore_eos':False,'max_new_tokens':2048},'measurement_requests':40,'distinct_issues':4,'concurrency':4,'warmup_requests':8,'warmup_output_tokens':8}
 spec_hash=hashlib.sha256(json.dumps(spec,sort_keys=True).encode()).hexdigest();spec['pilot_config_sha256']=spec_hash;(out/'pilot_config.json').write_text(json.dumps(spec,indent=2)+'\n')
 for r in warm+selected:
  r['rid']='natural-pilot-'+r['rid'];r['original_config_sha256']=r.get('config_sha256');r['config_sha256']=spec_hash;r['kind']='natural_length_pilot';r['source_output_cap']=r['output_tokens']
 for r in warm:r.update(output_tokens=8,ignore_eos=True)
 for r in selected:r.update(output_tokens=2048,ignore_eos=False)
 args=SimpleNamespace(concurrency=4,url='http://127.0.0.1:30002')
 async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=900,connect=60)) as session:
  for port in [30000,30001]:
   async with session.post(f'http://127.0.0.1:{port}/flush_cache?timeout=30') as response:
    body=await response.text();(out/f'{port}-flush.txt').write_text(str(response.status)+'\n'+body)
    if response.status!=200:raise RuntimeError('Pilot cache reset failed')
  await phase(session,args,warm,out,'warmup');await asyncio.sleep(1);await phase(session,args,selected,out,'measurement')
 actual=[json.loads(l) for l in (out/'measurement.requests.jsonl').read_text().splitlines()];lengths=sorted(r['completion_tokens'] for r in actual)
 def quantile(p):
  at=(len(lengths)-1)*p;i=int(at);j=min(i+1,len(lengths)-1);return lengths[i]+(lengths[j]-lengths[i])*(at-i)
 summary={'status':'complete','scope':spec['scope'],'requests':len(actual),'pilot_cap':2048,'min':min(lengths),'mean':sum(lengths)/len(lengths),'p50':quantile(.5),'p95':quantile(.95),'max':max(lengths),'over512':sum(n>512 for n in lengths),'fraction_over512':sum(n>512 for n in lengths)/len(lengths),'hit2048':sum(r['hit_output_cap'] for r in actual),'fraction_hit2048':sum(r['hit_output_cap'] for r in actual)/len(actual),'note':'If cap2048 is hit, true EOS lengths remain censored. Original recorded reply text lengths are a separate distribution.'}
 (out/'summary.json').write_text(json.dumps(summary,indent=2)+'\n');print(json.dumps(summary),flush=True)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);a=p.parse_args();asyncio.run(run(a.output))
