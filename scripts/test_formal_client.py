import asyncio,json,tempfile,unittest
from pathlib import Path
from aiohttp import web,ClientSession
from formal_client import TokenEvents,request

class EventsTests(unittest.TestCase):
 def test_cumulative_duplicate_and_coalescing(self):
  x=TokenEvents();x.accept([10],100);x.accept([10,11,12],300);x.accept([10,11,12],400)
  m=x.metrics(0);self.assertEqual(m['completion_tokens'],3);self.assertEqual(m['last_token_ns'],300);self.assertAlmostEqual(m['tpot_ms'],0.0001);self.assertAlmostEqual(m['coalesced_token_fraction'],2/3)
 def test_non_cumulative_rejected(self):
  x=TokenEvents();x.accept([10],100)
  with self.assertRaises(ValueError):x.accept([11],200)

class HttpTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  self.mode='ok'
  async def generate(req):
   payload=await req.json();r=web.StreamResponse(headers={'Content-Type':'text/event-stream'});await r.prepare(req)
   for ids in [[10],[10,11],[10,11]]:
    d={'output_ids':ids,'meta_info':{'completion_tokens':len(ids) if self.mode!='bad_usage' else 9,'prompt_tokens':len(payload['input_ids'])}}
    await r.write(('data: '+json.dumps(d)+'\n\n').encode())
   if self.mode!='truncated':await r.write(b'data: [DONE]\n\n')
   await r.write_eof();return r
  app=web.Application();app.router.add_post('/generate',generate);self.runner=web.AppRunner(app);await self.runner.setup();site=web.TCPSite(self.runner,'127.0.0.1',0);await site.start();self.url=f'http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}'
 async def asyncTearDown(self):await self.runner.cleanup()
 async def call(self):
  async with ClientSession() as s:return await request(s,self.url,{'rid':'test','input_ids':[1,2,3],'output_tokens':2})
 async def test_valid(self):
  r=await self.call();self.assertTrue(r['success']);self.assertEqual(r['completion_tokens'],2);self.assertEqual(len(r['token_events']),2)
 async def test_bad_usage(self):
  self.mode='bad_usage';r=await self.call();self.assertFalse(r['success']);self.assertIn('mismatch',r['error'])
 async def test_truncated(self):
  self.mode='truncated';r=await self.call();self.assertFalse(r['success']);self.assertIn('DONE',r['error'])
if __name__=='__main__':unittest.main()
