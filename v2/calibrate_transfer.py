"""Independent PD transfer/host calibration; descriptor events remain the transfer timing truth."""
import argparse,asyncio,json,time
from pathlib import Path
import aiohttp
from client import request
from calibration_driver import tokens
async def main(args):
    out=args.output;out.mkdir(exist_ok=False,parents=True)
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=900)) as session:
        with (out/'requests.jsonl').open('x') as journal:
            for ctx in args.contexts:
                for concurrency in args.concurrencies:
                    for output in args.outputs:
                        case=f'ctx{ctx}-c{concurrency}-o{output}';rows=[]
                        # Reuse P-side prefixes, flush D each batch to expose actual full handoff.
                        for sample in range(10+args.measurements):
                            async with session.post('http://127.0.0.1:30001/flush_cache?timeout=30') as r:
                                if r.status!=200:raise RuntimeError('Decode cache reset failed')
                            phase='warmup' if sample<10 else 'measurement'
                            for slot in range(concurrency):
                                rows.append({'rid':f'{args.rid_prefix}-{case}-s{sample}-{slot}','session_id':case+str(slot),'phase':phase,'turn':sample,'input_ids':tokens(ctx,ctx*100+slot),'output_tokens':output,'ignore_eos':True,'kind':'independent_synthetic_transfer_calibration'})
                            results=await asyncio.gather(*(request(session,args.url,r) for r in rows[-concurrency:]))
                            for result in results:
                                meta=result['server_meta'];n=result.get('completion_tokens',0)
                                if result['success'] and n>1 and meta.get('decode_throughput',0)>0 and meta.get('request_finished_ts'):
                                    server_first=meta['request_finished_ts']-(n-1)/meta['decode_throughput']
                                    client_first=result['start_wall_ns']/1e9+(result['first_token_ns']-result['start_ns'])/1e9
                                    result['independent_host']={'server_first_token_epoch_s':server_first,'outbound_first_token_ms':(client_first-server_first)*1000,'inbound_ms':(meta['request_received_ts']-result['start_wall_ns']/1e9)*1000 if meta.get('request_received_ts') else None,'source':'server timestamp plus decode_throughput algebra; retains signed clock/observation error'}
                                journal.write(json.dumps(result)+'\n');journal.flush()
                            if any(not r['success'] for r in results):raise RuntimeError('Calibration request failed: '+repr([r['error'] for r in results]))
                        print('completed',case,flush=True)
    (out/'complete.json').write_text(json.dumps({'status':'complete','qualified_for_validation':False,'contexts':args.contexts,'concurrencies':args.concurrencies,'outputs':args.outputs,'warmup_batches':10,'measurement_batches':args.measurements,'rid_prefix':args.rid_prefix,'note':'Descriptor byte/completion coverage and compute-overlap audit still required.'},indent=2)+'\n')
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--output',type=Path,required=True);p.add_argument('--url',default='http://127.0.0.1:30002');p.add_argument('--contexts',type=int,nargs='+',default=[512,2048,8192,16384]);p.add_argument('--concurrencies',type=int,nargs='+',default=[1,4,8]);p.add_argument('--outputs',type=int,nargs='+',default=[2,32]);p.add_argument('--measurements',type=int,default=30);p.add_argument('--rid-prefix',default='B');args=p.parse_args();
    if args.measurements<1 or any(x<1 for x in args.contexts+args.concurrencies+args.outputs):p.error('positive shapes and measurements required')
    asyncio.run(main(args))
