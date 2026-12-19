"""Native cumulative token-ID streaming; no dependency changes."""
import argparse,asyncio,collections,hashlib,json,time
from pathlib import Path
import aiohttp

class TokenEvents:
 def __init__(self):self.ids=[];self.events=[]
 def accept(self,ids,now):
  if not isinstance(ids,list) or not all(isinstance(x,int) for x in ids):raise ValueError('Missing/incompatible output_ids')
  if ids[:len(self.ids)]!=self.ids:raise ValueError('Non-cumulative token stream')
  n=len(ids)-len(self.ids)
  if n:self.events.append({'time_ns':now,'new_tokens':n,'cumulative_tokens':len(ids)})
  self.ids=ids.copy()
 def metrics(self,start):
  if not self.ids or not self.events:raise ValueError('No output tokens')
  first,last=self.events[0]['time_ns'],self.events[-1]['time_ns'];n=len(self.ids)
  return {'ttft_ms':(first-start)/1e6,'tpot_ms':None if n<2 else (last-first)/1e6/(n-1),'coalesced_token_fraction':sum(e['new_tokens'] for e in self.events if e['new_tokens']>1)/n,'first_token_ns':first,'last_token_ns':last,'completion_tokens':n}

async def request(session,url,row):
 start=time.perf_counter_ns();wall=time.time_ns();events=TokenEvents();done=None;meta={};err=None
 try:
  payload={'rid':row['rid'],'input_ids':row['input_ids'],'sampling_params':{'temperature':0,'max_new_tokens':row['output_tokens'],'ignore_eos':True},'stream':True}
  async with session.post(url+'/generate',json=payload) as response:
   if response.status!=200:raise RuntimeError(f'HTTP {response.status}: '+(await response.text())[:500])
   async for raw in response.content:
    line=raw.decode().strip()
    if not line.startswith('data:'):continue
    data=line[5:].strip();now=time.perf_counter_ns()
    if data=='[DONE]':done=now;break
    obj=json.loads(data)
    if obj.get('error'):raise RuntimeError(str(obj['error']))
    events.accept(obj.get('output_ids'),now);meta=obj.get('meta_info',{})
  if done is None:raise ValueError('Missing DONE')
  if len(events.ids)!=row['output_tokens'] or meta.get('completion_tokens')!=len(events.ids):raise ValueError('Token/usage count mismatch: '+repr(meta))
  if meta.get('prompt_tokens')!=len(row['input_ids']):raise ValueError('Input token count mismatch')
 except Exception as exc:err=repr(exc)
 result={k:v for k,v in row.items() if k!='input_ids'}
 result.update(success=err is None,error=err,start_ns=start,start_wall_ns=wall,end_ns=done or time.perf_counter_ns(),output_ids=events.ids,token_events=events.events,server_meta=meta)
 if events.ids:
  result.update(events.metrics(start))
  result['e2e_ms']=(result['end_ns']-start)/1e6
  result['tail_after_last_token_ms']=(result['end_ns']-result['last_token_ns'])/1e6
 return result

async def phase(session,args,rows,out,phase_name):
 groups=collections.OrderedDict()
 for row in rows:groups.setdefault(row['session_id'],[]).append(row)
 sem=asyncio.Semaphore(args.concurrency);active=peak=0;records=[]
 with (out/(phase_name+'.requests.jsonl')).open('x') as journal:
  async def one(turns):
   nonlocal active,peak
   async with sem:
    for row in turns:
     active+=1;peak=max(peak,active)
     try:r=await request(session,args.url,row)
     finally:active-=1
     journal.write(json.dumps(r)+'\n');journal.flush();records.append(r)
     if not r['success']:break
  begin=time.perf_counter_ns();await asyncio.gather(*(one(v) for v in groups.values()));end=time.perf_counter_ns()
 summary={'phase':phase_name,'start_ns':begin,'end_ns':end,'wall_s':(end-begin)/1e9,'expected':len(rows),'attempted':len(records),'successful':sum(r['success'] for r in records),'peak_inflight':peak}
 (out/(phase_name+'.summary.json')).write_text(json.dumps(summary,indent=2)+'\n')
 if summary['successful']!=len(rows):raise RuntimeError('Incomplete phase: '+repr(summary))
 return summary

async def main(args):
 out=args.output;out.mkdir(parents=True,exist_ok=False)
 rows=[json.loads(s) for s in args.input.read_text().splitlines()];manifest={'input':str(args.input),'input_sha256':hashlib.sha256(args.input.read_bytes()).hexdigest(),'concurrency':args.concurrency,'status':'started','url':args.url}
 try:
  frozen=json.loads(args.input_manifest.read_text())
  expected=next(x['sha256'] for x in frozen['files'] if x['file']==str(args.input))
  if manifest['input_sha256']!=expected:raise ValueError('Frozen input hash mismatch')
  async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=600,connect=60)) as session:
   # Verify native protocol using a held-out warmup input before measurement.
   probe=dict(next(r for r in rows if r['phase']=='warmup'));probe['rid']+='-protocol';probe['output_tokens']=8
   r=await request(session,args.url,probe);(out/'protocol.json').write_text(json.dumps(r,indent=2)+'\n')
   if not r['success']:raise RuntimeError('Protocol preflight failed: '+str(r['error']))
   # Record P/D introspection without treating missing optional metrics as success evidence.
   for port in [30000,30001]:
    for endpoint in ['get_server_info','metrics']:
     try:
      async with session.get(f'http://127.0.0.1:{port}/{endpoint}') as response:
       (out/f'{port}-{endpoint}.txt').write_text(str(response.status)+'\n'+await response.text())
     except Exception as exc:(out/f'{port}-{endpoint}.txt').write_text(repr(exc))
   # Remove protocol requests and prior levels from both worker caches before warmup.
   for port in [30000,30001]:
    async with session.post(f'http://127.0.0.1:{port}/flush_cache?timeout=30') as response:
     body=await response.text();(out/f'{port}-flush.txt').write_text(str(response.status)+'\n'+body)
     if response.status!=200:raise RuntimeError('Cache reset failed on '+str(port))
   for name in ['warmup','measurement']:
    if name=='measurement':await asyncio.sleep(1)
    manifest[name]=await phase(session,args,[r for r in rows if r['phase']==name],out,name)
   manifest['status']='complete'
 except Exception as exc:manifest.update(status='failed',error=repr(exc));raise
 finally:(out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--input',type=Path,required=True);p.add_argument('--output',type=Path,required=True);p.add_argument('--concurrency',type=int,required=True);p.add_argument('--input-manifest',type=Path,required=True);p.add_argument('--url',default='http://127.0.0.1:30002');asyncio.run(main(p.parse_args()))
