import json,tempfile,unittest
from pathlib import Path
from audit_calibration import audit_transfers,audit_memory
class AuditTests(unittest.TestCase):
 def test_reused_handle_and_censored_transfer(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'transfer.jsonl';rows=[]
   for start in [100,200]:
    r={'pid':1,'notif':'room_kv','handle':'same','start_ns':start,'post_return_ns':start+10,'bytes':12,'kind':'attention_or_other_state'}
    rows.extend([{**r,'event':'submit'},{**r,'event':'completion_poll','state':'DONE','done_polled_ns':start+20}])
   rows.append({**r,'start_ns':300,'post_return_ns':310,'event':'submit'})
   p.write_text(''.join(json.dumps(r)+'\n' for r in rows));result,matched=audit_transfers([p])
   self.assertEqual(len(matched),2);self.assertEqual(len(result['censored_at_capture_end']),1);self.assertEqual(result['issues'],[])
 def test_err_is_not_success(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'t';r={'pid':1,'notif':'n','handle':'h','start_ns':1,'post_return_ns':2,'bytes':12,'kind':'recurrent'}
   p.write_text(json.dumps({**r,'event':'submit'})+'\n'+json.dumps({**r,'event':'completion_poll','state':'ERR','done_polled_ns':3})+'\n');a,done=audit_transfers([p]);self.assertEqual(done,[]);self.assertEqual(len(a['issues']),1)
 def test_decode_physical_slots_include_preallocation(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'m';r={'scenario':{'role':'decode'},'storage_inventory':[{'path':'request_table','shape':[49,32772],'device':'cuda:0','storage_bytes':10}], 'occupancy':{'requests':{'size':16,'available':47}},'pool_capacities':{},'allocator':{'reserved':100},'host_process_rss_bytes':200}
   p.write_text(json.dumps(r)+'\n');a=audit_memory([p])['decode'];self.assertEqual(a['occupancy']['requests']['max_used_from_declared_size'],1);self.assertEqual(a['negative_used_samples'],0)
if __name__=='__main__':unittest.main()
