"""Real-server synthetic calibration. Requested and observed shapes are distinct evidence."""
import argparse,asyncio,hashlib,json,time
from pathlib import Path
import aiohttp
from capacity import extract_limits,check
P=Path('/u/jsun20/dynosim_pd')
def write_control(path,data):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(data));tmp.replace(path)
def tokens(n,seed):return [100+((seed*104729+i*31)%20000) for i in range(n)]
async def main(args):
    cfg=json.loads((args.config).read_text());cal=cfg['calibration'];out=args.output;out.mkdir(parents=True,exist_ok=True);control=out/'control.json';summaries=[]
    points=[];skipped=[]
    for b in cal['batch']:
        for total in cal['prefill_new_tokens']:
            if total%b:continue
            for prefix in cal['prefix_tokens']:
                if prefix+total//b+1<=cfg['context_length']:points.append({'kind':'prefill','batch':b,'new_tokens':total,'prefix':prefix,'split':'calibration'})
    for b in cal['batch']:
        for context in cal['decode_context']:points.append({'kind':'decode','batch':b,'context':context,'split':'calibration'})
    for b in cal['holdout_batch']:
        for context in cal['holdout_context']:points.append({'kind':'decode','batch':b,'context':context,'split':'shape_holdout'})
    if cal.get('explicit_points') is not None:points=cal['explicit_points']
    (out/'requested_points.json').write_text(json.dumps(points,indent=2)+'\n')
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=900)) as session:
        async with session.get(args.url+'/get_server_info') as response:
            response.raise_for_status();limits=extract_limits(json.loads(await response.text()))
        (out/'actual_capacity.json').write_text(json.dumps(limits,indent=2)+'\n')
        async def generate(ids,n):
            payload={'input_ids':ids,'sampling_params':{'temperature':0,'max_new_tokens':n,'ignore_eos':True},'stream':False}
            async with session.post(args.url+'/generate',json=payload) as r:
                text=await r.text()
                if r.status!=200:raise RuntimeError(f'HTTP {r.status}: '+text[:1000])
                values=json.loads(text);values=values if isinstance(values,list) else [values]
                if len(values)!=len(ids):raise RuntimeError('Batch response count mismatch')
                if any(v.get('meta_info',{}).get('completion_tokens')!=n for v in values):raise RuntimeError('Calibration token count mismatch')
        for index,point in enumerate(points):
            b=point['batch'];point_id=f'point{index:03d}';beg=time.perf_counter_ns()
            feasibility=check(point,limits)
            if not feasibility['feasible_lower_bound']:
                skipped.append({'point_id':point_id,'requested':point,'capacity_check':feasibility})
                (out/'skipped_capacity.json').write_text(json.dumps(skipped,indent=2)+'\n')
                continue
            async with session.post(args.url+'/flush_cache?timeout=30') as r:
                if r.status!=200:raise RuntimeError('Cache reset failed: '+await r.text())
            prefixes=[tokens(point.get('prefix',0),index*32+j) for j in range(b)]
            if point.get('prefix',0):
                write_control(control,{'observe':True,'point_id':point_id,'phase':'prime','requested':point})
                await generate(prefixes,1)
            for sample in range(cal['warmup']+cal['samples']):
                phase='warmup' if sample<cal['warmup'] else 'measurement'
                write_control(control,{'observe':True,'point_id':point_id,'phase':phase,'sample':sample,'requested':point})
                if point['kind']=='prefill':ids=[prefixes[j]+tokens(point['new_tokens']//b,index*100000+sample*32+j+1) for j in range(b)];n=1
                else:ids=[tokens(point['context'],index*100000+j) for j in range(b)];n=2
                await generate(ids,n)
            record={'point_id':point_id,'requested':point,'completed_samples':cal['samples'],'elapsed_s':(time.perf_counter_ns()-beg)/1e9};summaries.append(record)
            (out/'progress.json').write_text(json.dumps(summaries,indent=2)+'\n');print(json.dumps(record),flush=True)
    write_control(control,{'observe':False});(out/'driver_complete.json').write_text(json.dumps({'status':'complete','requested_points':len(points),'points':len(summaries),'capacity_skipped':len(skipped),'note':'Forward-event coverage must be validated separately; request completions are not proof of batch shape coverage.'},indent=2)+'\n')
if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--config',type=Path,required=True);ap.add_argument('--output',type=Path,required=True);ap.add_argument('--url',default='http://127.0.0.1:30000');asyncio.run(main(ap.parse_args()))
