import unittest
from nixl_transfer_benchmark import consume_notifications

class Notifications(unittest.TestCase):
 def test_bytes_remote_matches_string_map(self):
  remaining={b'trial-0-attention',b'trial-0-recurrent'};seen=[]
  messages={'transfer-sender':[b'trial-0-attention',b'trial-0-recurrent']}
  consume_notifications(messages,b'transfer-sender',remaining,seen)
  self.assertEqual(remaining,set());self.assertEqual(messages,{'transfer-sender':[]});self.assertEqual(len(seen),2)
 def test_wrong_peer_rejected(self):
  with self.assertRaises(RuntimeError):consume_notifications({'wrong':[b'tag']},b'correct',{b'tag'},[])
 def test_wrong_or_duplicate_tag_rejected(self):
  for tags in [[b'wrong'],[b'tag',b'tag']]:
   with self.assertRaises(RuntimeError):consume_notifications({'sender':tags},b'sender',{b'tag'},[])
if __name__=='__main__':unittest.main()
