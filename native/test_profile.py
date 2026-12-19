import json,tempfile,unittest
from pathlib import Path
import numpy as np
from native_profile import validate_npz,validate
class NativeContractTests(unittest.TestCase):
 def arrays(self):return dict(prefill_isl=np.array([1.,128.]),prefill_ttft_ms=np.array([1.,3.]),decode_active_kv_tokens=np.array([1.,512.]),decode_context_length=np.array([1.,256.]),decode_itl=np.array([[1.,2.],[3.,4.]]))
 def test_axis_and_shape_validation(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'p.npz';a=self.arrays();np.savez(p,**a);validate_npz(p)
   np.savez(p,**{**a,'decode_context_length':np.array([256.,1.])})
   with self.assertRaises(ValueError):validate_npz(p)
   np.savez(p,**{**a,'decode_itl':np.ones((1,2))})
   with self.assertRaises(ValueError):validate_npz(p)
 def test_draft_does_not_pass_review(self):
  p=Path(__file__).resolve().parents[1]/'configs/native_profile.design.json'
  with self.assertRaisesRegex(ValueError,'draft'):validate(json.loads(p.read_text()))
 def test_custom_extensions_are_rejected(self):
  with self.assertRaisesRegex(ValueError,'native'):validate({'scope':'custom_extension'})
if __name__=='__main__':unittest.main()
