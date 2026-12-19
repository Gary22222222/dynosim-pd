import argparse,asyncio,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from aiohttp import web,ClientSession
from client import request
from budget import usage,profile_gate
from report import paired,hierarchical_mean_ci
class BudgetTests(unittest.TestCase):
 def test_pending_reserved_and_completed_actual(self):
  ledger={'phase_limits':{'A':2,'reserve':2.5},'jobs':[{'job_id':'1','phase':'reserve','gpus':2,'wall_minutes':45},{'job_id':'2','phase':'A','gpus':1,'wall_minutes':115}]}
  with patch('budget.subprocess.check_output',return_value='1|COMPLETED|600|gres/gpu=2|\n2|PENDING|0||\n'):
   u=usage(ledger);self.assertAlmostEqual(u['actual_gpu_hours'],1/3);self.assertAlmostEqual(u['reserved_total_gpu_hours'],1/3+115/60)
 def test_unknown_accounting_fail_closed(self):
  with patch('budget.subprocess.check_output',return_value=''):
   with self.assertRaises(RuntimeError):usage({'phase_limits':{'A':2},'jobs':[{'job_id':'x','phase':'A','gpus':1,'wall_minutes':115}]})
 def test_missing_profile_gate_closed(self):
  with tempfile.TemporaryDirectory() as tmp:
   with patch('budget.ROOT',Path(tmp)):
    with self.assertRaises(RuntimeError):profile_gate()
class NativeStreamTests(unittest.IsolatedAsyncioTestCase):
 async def asyncSetUp(self):
  async def handler(req):
   payload=await req.json();r=web.StreamResponse(headers={'Content-Type':'text/event-stream'});await r.prepare(req)
   for ids in [[10],[10,11],[10,11]]:
    await r.write(('data: '+json.dumps({'output_ids':ids,'meta_info':{'completion_tokens':len(ids),'prompt_tokens':3,'finish_reason':{'type':'stop'}}})+'\n\n').encode())
   await r.write(b'data: [DONE]\n\n');return r
  app=web.Application();app.router.add_post('/generate',handler);self.runner=web.AppRunner(app);await self.runner.setup();site=web.TCPSite(self.runner,'127.0.0.1',0);await site.start();self.url=f'http://127.0.0.1:{site._server.sockets[0].getsockname()[1]}'
 async def asyncTearDown(self):await self.runner.cleanup()
 async def test_natural_short_output_and_fixed_rejection(self):
  row={'rid':'x','input_ids':[1,2,3],'output_tokens':128,'ignore_eos':False}
  async with ClientSession() as session:
   natural=await request(session,self.url,row);self.assertTrue(natural['success']);self.assertFalse(natural['hit_output_cap']);self.assertEqual(natural['completion_tokens'],2)
   fixed=await request(session,self.url,{**row,'ignore_eos':True});self.assertFalse(fixed['success'])
class PairTests(unittest.TestCase):
 def test_pair_definition_mismatch_is_error(self):
  real={'track':'natural','rep':0,'concurrency':1,'config_sha256':'a','trace_sha256':'b','metric':'ttft_ms','statistic':'mean','unit':'ms','real':100}
  sim={**real,'sim':110};r=paired([real],[sim]);self.assertAlmostEqual(r[0]['ape_pct'],10)
  with self.assertRaises(ValueError):paired([real],[{**sim,'unit':'seconds'}])
 def test_no_ci_from_single_run(self):
  with self.assertRaises(ValueError):hierarchical_mean_ci([[{'session_id':'a','ttft_ms':1}]],'ttft_ms')
if __name__=='__main__':unittest.main()
