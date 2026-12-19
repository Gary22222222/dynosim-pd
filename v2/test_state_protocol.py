"""Protocol negative controls: incomplete warmup/reset must never release measurement."""
import hashlib,json,tempfile,unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from aiohttp import web
import client
class StateProtocolTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.base=Path(self.tmp.name);self.flushes=0;self.rids=[];self.fail_flush=False;self.fail_warm=False
  async def generate(req):
   p=await req.json();self.rids.append(p['rid'])
   if self.fail_warm and p['rid']=='warm1':return web.Response(status=500,text='injected warmup failure')
   n=p['sampling_params']['max_new_tokens'];response=web.StreamResponse(headers={'Content-Type':'text/event-stream'});await response.prepare(req)
   await response.write(('data: '+json.dumps({'output_ids':list(range(n)),'meta_info':{'id':p['rid'],'completion_tokens':n,'prompt_tokens':len(p['input_ids']),'finish_reason':{'type':'length'}}})+'\n\ndata: [DONE]\n\n').encode());return response
  async def flush(req):
   self.flushes+=1
   return web.Response(status=400,text='injected flush failure') if self.fail_flush and self.flushes==3 else web.Response(text='Cache flushed.\n')
  app=web.Application();app.router.add_post('/generate',generate);app.router.add_post('/flush_cache',flush);app.router.add_get('/get_server_info',lambda r:web.json_response({}));app.router.add_get('/metrics',lambda r:web.Response(text='# fixture'))
  self.runner=web.AppRunner(app);await self.runner.setup();site=web.TCPSite(self.runner,'127.0.0.1',0);await site.start();self.port=site._server.sockets[0].getsockname()[1]
  rows=[]
  for phase in ['warmup','measurement']:
   for i in range(2):rows.append({'rid':('warm' if phase=='warmup' else 'measure')+str(i),'session_id':phase,'turn':i,'phase':phase,'input_ids':[1,2,3],'output_tokens':128,'ignore_eos':True,'track':'controlled','rep':0,'split':'validation'})
  source=self.base/'input.jsonl';source.write_text(''.join(json.dumps(r)+'\n' for r in rows));manifest=self.base/'inputs.json';manifest.write_text(json.dumps({'files':[{'file':str(source),'sha256':hashlib.sha256(source.read_bytes()).hexdigest()}],'model':'fixture','revision':'fixture','config_sha256':'fixture','trace_sha256':'fixture'}));self.args=SimpleNamespace(input=source,input_manifest=manifest,output=self.base/'out',concurrency=1,url=f'http://127.0.0.1:{self.port}')
 async def asyncTearDown(self):await self.runner.cleanup();self.tmp.cleanup()
 async def test_post_warmup_reset_and_barrier(self):
  with patch.object(client,'WORKER_PORTS',(self.port,self.port)):await client.main(self.args)
  m=json.loads((self.args.output/'manifest.json').read_text());self.assertEqual(m['measurement_cache_policy'],'cold_after_warmup');self.assertGreaterEqual(m['warmup_to_measurement_barrier_ms'],1000);self.assertEqual(self.flushes,4)
  events=[json.loads(l) for l in (self.args.output/'state_transitions.jsonl').read_text().splitlines()];at={r['event']:r['time_ns'] for r in events};self.assertLess(at['post_warmup_reset_complete'],at['barrier_release']);self.assertEqual(m['warmup']['peak_active_sessions'],1)
 async def test_failed_post_warmup_reset_blocks_measurement(self):
  self.fail_flush=True
  with patch.object(client,'WORKER_PORTS',(self.port,self.port)):
   with self.assertRaisesRegex(RuntimeError,'Post-warmup cache reset failed'):await client.main(self.args)
  self.assertFalse(any(r.startswith('measure') for r in self.rids));self.assertFalse((self.args.output/'measurement.requests.jsonl').exists())
 async def test_failed_warmup_blocks_reset_and_measurement(self):
  self.fail_warm=True
  with patch.object(client,'WORKER_PORTS',(self.port,self.port)):
   with self.assertRaisesRegex(RuntimeError,'Incomplete phase'):await client.main(self.args)
  self.assertEqual(self.flushes,2);self.assertFalse(any(r.startswith('measure') for r in self.rids))
if __name__=='__main__':unittest.main()
