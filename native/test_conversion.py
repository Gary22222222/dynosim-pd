import json,tempfile,unittest
from pathlib import Path
from dynamo.planner.monitoring.perf_metrics import _convert_prefill_profiling,_convert_decode_profiling
class InstalledLoaderContract(unittest.TestCase):
 def test_decode_fraction_mean_context_ms(self):
  with tempfile.TemporaryDirectory() as d:
   (Path(d)/'decode_raw_data.json').write_text(json.dumps({'x_kv_usage':[.25],'y_context_length':[128.],'z_itl':[12.5],'max_kv_tokens':4096}))
   r=_convert_decode_profiling(d)[0];self.assertEqual(r.scheduled_requests.sum_decode_kv_tokens,1024);self.assertEqual(r.scheduled_requests.num_decode_requests,8);self.assertAlmostEqual(r.wall_time,.0125)
 def test_prefill_token_ms(self):
  with tempfile.TemporaryDirectory() as d:
   (Path(d)/'prefill_raw_data.json').write_text(json.dumps({'prefill_isl':[768],'prefill_ttft':[95.]}))
   r=_convert_prefill_profiling(d)[0];self.assertEqual(r.scheduled_requests.sum_prefill_tokens,768);self.assertEqual(r.scheduled_requests.num_prefill_requests,1);self.assertAlmostEqual(r.wall_time,.095)
if __name__=='__main__':unittest.main()
