import contextlib,io,json,tempfile,unittest
from pathlib import Path
from nixl_transfer_benchmark import parts,STREAMS,ITEM,STATE
from native_transfer_fit import fit,validate,sha
class TransferContractTests(unittest.TestCase):
 def dataset(self,path,job,tokens):
  path.mkdir();rows=[]
  for i,n in enumerate(tokens):
   size=n*65536;ms=size/2e9*1000
   for sample in range(3):rows.append({'case_index':i,'case':{'tokens':n,'concurrency':1,'mixed_state':False},'sample':sample,'split':'warmup' if sample==0 else 'measurement','verified':True,'transfers':[{'slot':0,'kind':'attention','bytes':size,'elapsed_ms':ms,'start_ns':0,'done_polled_ns':int(ms*1e6),'poll_interval_ms':.001}]})
  (path/'trials.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in rows));(path/'complete.json').write_text(json.dumps({'status':'complete','trials':len(rows)}));(path/'metadata.json').write_text(json.dumps({'job_id':job,'case_count':len(tokens),'warmup':1,'measurements':2,'plan_sha256':'fixture'}))
 def test_layout_bytes_and_nonoverlap(self):
  stride=STREAMS*8192*ITEM+STATE;case={'tokens':128,'concurrency':2,'mixed_state':True}
  for slot in [0,1]:
   p=parts(case,slot,stride,8192);self.assertEqual(sum(n for _,n in p['attention']),128*65536);self.assertEqual(sum(n for _,n in p['recurrent']),153944064);self.assertTrue(all(slot*stride<=start and start+n<=(slot+1)*stride for segments in p.values() for start,n in segments))
 def test_frozen_scalar_and_independent_holdout(self):
  with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
   cal=Path(d)/'cal';val=Path(d)/'val';self.dataset(cal,'cal',[128,512]);self.dataset(val,'val',[256]);fit(cal);p=cal/'native_scalar_parameter.json';before=sha(p);self.assertAlmostEqual(json.loads(p.read_text())['native_value_GB_s'],2.)
   validate(val,cal);self.assertEqual(before,sha(p));r=json.loads((val/'validation.json').read_text());self.assertTrue(r['no_refit_on_validation']);self.assertTrue(r['attention_only_C1_qualified']);self.assertFalse(r['mixed_state_native_qualified'])
 def test_overlapping_validation_shapes_rejected(self):
  with tempfile.TemporaryDirectory() as d,contextlib.redirect_stdout(io.StringIO()):
   cal=Path(d)/'cal';val=Path(d)/'val';self.dataset(cal,'cal',[128,512]);self.dataset(val,'val',[128]);fit(cal)
   with self.assertRaises(AssertionError):validate(val,cal)
 def test_truncated_trials_rejected(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'cal';self.dataset(p,'cal',[128,512]);rows=(p/'trials.jsonl').read_text().splitlines();(p/'trials.jsonl').write_text('\n'.join(rows[:-1])+'\n')
   with self.assertRaises(AssertionError):fit(p)
if __name__=='__main__':unittest.main()
