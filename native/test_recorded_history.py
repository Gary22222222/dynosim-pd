import copy,json,tempfile,unittest
from pathlib import Path
from qualify_recorded_history import adapt,qualify_report
class RecordedHistoryContract(unittest.TestCase):
 def test_prefix_identity_includes_parent_context(self):
  with tempfile.TemporaryDirectory() as d:
   rows=[{'input_ids':ids,'rid':str(i),'session_id':str(i),'phase':'measurement','turn':0,'output_tokens':2} for i,ids in enumerate([[1,7],[2,7],[1,7,8]])]
   result=adapt(rows,Path(d));encoded=[json.loads(l)['hash_ids'] for l in (Path(d)/'measurement.mooncake.jsonl').read_text().splitlines()]
   self.assertTrue(result['all_pair_token_lcp_equals_block_lcp']);self.assertNotEqual(encoded[0][1],encoded[1][1]);self.assertEqual(encoded[0],encoded[2][:2])
 def fixture(self):
  source=[];actual=[]
  for sid,end in [('a',10.),('b',12.)]:
   for turn,(start,stop) in enumerate([(0.,end),(end+5,end+10)]):
    source.append({'session_id':sid,'turn':turn,'phase':'measurement','input_ids':[1,2],'output_tokens':2,'tool_delay_ms':5})
    actual.append({'session_id':sid,'turn_index':turn,'arrival_time_ms':start,'terminal_time_ms':stop,'input_length':2,'output_length':2,'terminal_status':'completed','decode_reused_input_tokens':0})
  return {'per_request':actual,'summary':{'completed_requests':4}},source
 def test_session_cap_includes_tool_wait_and_rejects_wrong_delay(self):
  report,source=self.fixture();result=qualify_report(report,source,2);self.assertEqual(result['peak_active_sessions_including_tool_wait'],2)
  report['per_request'][1]['arrival_time_ms']-=1
  with self.assertRaisesRegex(AssertionError,'gate mismatch'):qualify_report(report,source,2)
 def test_rejects_modified_prompt(self):
  report,source=self.fixture();report['per_request'][0]['input_length']=1
  with self.assertRaisesRegex(AssertionError,'Prompt length'):qualify_report(report,source,2)
if __name__=='__main__':unittest.main()
