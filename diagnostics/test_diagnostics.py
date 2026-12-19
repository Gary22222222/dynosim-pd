import json,os,signal,subprocess,sys,tempfile,time,unittest
from pathlib import Path
sys.path.insert(0,'/u/jsun20/dynosim_pd/v2')
from capacity import check,extract_limits
from managed_shutdown import stop,classify
from analyze_latency import parse_log
class Tests(unittest.TestCase):
 def test_infeasible_grid_bounds(self):
  limits=extract_limits({'max_total_num_tokens':251693,'context_length':32768,'max_running_requests':16,'internal_states':[{'max_mamba_cache_size':94}],'page_size':1})
  self.assertFalse(check({'kind':'decode','batch':16,'context':16384},limits)['feasible_lower_bound'])
  self.assertTrue(check({'kind':'decode','batch':15,'context':16384},limits)['feasible_lower_bound'])
  self.assertFalse(check({'kind':'prefill','batch':16,'prefix':16384,'new_tokens':128},limits)['feasible_lower_bound'])
 def test_missing_capacity_fails_closed(self):
  with self.assertRaises(ValueError):extract_limits({'max_running_requests':16})
 def test_stats_join_uses_room_and_preserves_window(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'log';p.write_text('ReqTimeStats(rid=a, bootstrap_room=123, input_len=10, cached_input_len=5, output_len=1, type=prefill): queue_duration=1.20ms, forward_duration=20.00ms\nDECODE_KV_COMPLETE rid=a bootstrap_room=123 ts_ns=100\nDECODE_KV_READY count=1 rids=[\'a\'] ts_ns=110\nDECODE_BATCH_ADMIT rid=a ts_ns=120\n')
   r,e,d=parse_log(p);self.assertEqual(r['a']['bootstrap_room'],123);self.assertEqual(r['a']['forward_duration_ms'],20);self.assertEqual(e['a']['DECODE_KV_READY'],110);self.assertEqual(d,[])
 def test_shutdown_keeps_actual_selfkill_status(self):
  with tempfile.TemporaryDirectory() as tmp:
   p=Path(tmp)/'log';p.write_text('Gracefully exiting... Remaining number of requests 0.\nkill_process_tree called: parent_pid=10, include_parent=True, pid=10\n')
   d=classify({'root_pid':10,'signals_sent_by_project':[]},137,p)
   self.assertTrue(d['library_selfkill_marker']);self.assertEqual(d['shell_wait_exit_status'],137);self.assertIn('not proof',d['exit_classification'])
 def test_tree_shutdown_has_no_live_survivors(self):
  child=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])
  try:
   r=stop(child.pid,timeout=1,interval=.02);child.wait(timeout=3);self.assertEqual(r['surviving_live_pids'],[]);self.assertEqual(child.returncode,-signal.SIGTERM)
  finally:
   if child.poll() is None:child.kill();child.wait()
if __name__=='__main__':unittest.main()
