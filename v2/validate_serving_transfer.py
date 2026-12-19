"""Independent SGLang PD transfer validation of a frozen native bandwidth.
Reported handoff spans include chunk production/overlap; not pure wire times.
"""
import argparse,collections,hashlib,json,sys
from pathlib import Path
from audit_calibration import audit_transfers
from isolation_log_parser import parse_log

def validate(root,calibration):
 parameter=calibration/'native_scalar_parameter.json';f=json.loads(parameter.read_text());assert hashlib.sha256((calibration/'trials.jsonl').read_bytes()).hexdigest()==f['source_trials_sha256']
 assert (root/'calibration/complete.json').is_file();bw=f['bytes_per_second'];report,completed=audit_transfers(sorted((root/'transfer').glob('*.jsonl')))
 assert not report['issues'];byroom=collections.defaultdict(list)
 for event in completed:byroom[event['room']].append(event)
 dec,_,_=parse_log(root/'decode.log');pairs=[]
 for line in (root/'calibration/requests.jsonl').read_text().splitlines():
  r=json.loads(line)
  if r['phase']!='measurement':continue
  assert r['success'];room=str(dec[r['rid']]['bootstrap_room']);events=byroom[room];assert events
  a=sum(e['bytes'] for e in events if e['kind']=='attention_or_other_state');state=sum(e['bytes'] for e in events if e['kind']=='recurrent');span=(max(e['done_polled_ns'] for e in events)-min(e['start_ns'] for e in events))/1e6;prediction=1000*a/bw
  pairs.append({'rid':r['rid'],'session_id':r['session_id'],'sample':r['turn'],'room':room,'attention_bytes':a,'recurrent_bytes':state,'observed_handoff_span_ms':span,'native_attention_only_ms':prediction,'signed_error_pct':100*(prediction-span)/span,'APE_pct':100*abs(prediction-span)/span,'all_payload_serial_diagnostic_ms':1000*(a+state)/bw})
 result={'status':'independent_serving_validation_complete','calibration_job_id':f['source_job_id'],'validation_job_id':root.name.split('_')[-1],'frozen_parameter_sha256':hashlib.sha256(parameter.read_bytes()).hexdigest(),'pairs':len(pairs),'mean_APE_pct':sum(r['APE_pct'] for r in pairs)/len(pairs),'censored_transfers':len(report['censored_at_capture_end']),'scope':'actual SGLang handoff observed spans, includes state/chunking/compute overlap and poll return; scalar native attention-only prediction is evaluated honestly','no_refit':True}
 (root/'serving_transfer_pairs.jsonl').write_text(''.join(json.dumps(r)+'\n' for r in pairs));(root/'serving_transfer_validation.json').write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result))
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--root',type=Path,required=True);p.add_argument('--calibration',type=Path,required=True);a=p.parse_args();validate(a.root,a.calibration)
