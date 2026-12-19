import json,os,tempfile,types,unittest
from pathlib import Path
import transfer_observer as o
class Tests(unittest.TestCase):
 def test_bytes_and_done_are_observed_separately(self):
  class Agent:
   def check_xfer_state(self,handle):return 'DONE'
  class Manager:
   def __init__(self):self.agent=Agent()
   def _send_kvcache_generic(self,peer_name,src_data_ptrs,dst_data_ptrs,item_lens,prefill_data_indices,dst_data_indices,dst_gpu_id,notif,state_type=None,src_mem_kind='VRAM',dst_mem_kind='VRAM',force_flat=False,bypass_prepped=False):return 'attention-handle'
   def _send_mamba_state(self,peer_name,prefill_state_indices,src_state_data_ptrs,src_state_item_lens,dst_state_data_ptrs,dst_state_indices,dst_gpu_id,notif,src_layer_ids=None,dst_layer_ids=None):return 'state-handle'
   def add_transfer_request(self,bootstrap_room,kv_indices,index_slice,is_last_chunk,chunk_id,aux_index=None,state_indices=None,num_kv_tokens=None):return 'enqueued'
  old=os.environ.get('DYNOSIM_TRANSFER_DIR')
  with tempfile.TemporaryDirectory() as tmp:
   os.environ['DYNOSIM_TRANSFER_DIR']=tmp;o.install(types.SimpleNamespace(NixlKVManager=Manager));m=Manager()
   h=m._send_kvcache_generic('p',[1,2],[3,4],[10,20],[0,1],[0,1],0,'r0')
   self.assertEqual(m.agent.check_xfer_state(h),'DONE')
   h=m._send_mamba_state('p',[0],[1,2],[30,40],[3,4],[0],0,'r0_s');m.agent.check_xfer_state(h)
   rows=[json.loads(line) for path in Path(tmp).glob('*.jsonl') for line in path.read_text().splitlines()]
   done=[r for r in rows if r['event']=='completion_poll'];self.assertEqual([r['bytes'] for r in done],[60,70]);self.assertTrue(all(r['done_polled_ns']>=r['start_ns'] for r in done))
  if old is None:os.environ.pop('DYNOSIM_TRANSFER_DIR',None)
  else:os.environ['DYNOSIM_TRANSFER_DIR']=old
if __name__=='__main__':unittest.main()
