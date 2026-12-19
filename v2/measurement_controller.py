"""Budget-limited continuation of explicitly authorized hardware measurement repeats.
No retries, installs, model tuning or simulator qualification changes.
"""
import argparse,fcntl,json,math,subprocess,sys,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
LIVE={'PENDING','RUNNING','CONFIGURING','COMPLETING','SUSPENDED','REQUEUED','RESIZING'}
def command(args):return subprocess.check_output(args,text=True).strip()
def save(path,d):path.write_text(json.dumps(d,indent=2)+'\n')
def step(state):
 from measurement_protocol import verify
 from audit_real_measurement import audit
 verify(ROOT/'measurement_protocol.json')
 ledger=json.loads((ROOT/'budget.json').read_text());jobs=[j for j in ledger['jobs'] if j.get('purpose')=='real_measurement']
 for job in jobs:
  raw=command(['sacct','-X','-n','-P','-j',job['job_id'],'--format=JobIDRaw,State,ExitCode,ElapsedRaw'])
  rows=[r.split('|') for r in raw.splitlines() if r.split('|')[0]==job['job_id']]
  if not rows:return {'status':'waiting_accounting','job_id':job['job_id']}
  row=rows[0];status=row[1].split()[0].rstrip('+')
  if status in LIVE:return {'status':'waiting_job','job_id':job['job_id'],'slurm_state':status}
  if status!='COMPLETED' or row[2]!='0:0':return {'status':'stopped','reason':'Job did not complete successfully','job_id':job['job_id'],'slurm_state':status,'exit_code':row[2]}
  rep=job.get('rep',0);stage=job['phase'];root=Path('/work/nvme/bcjw/jsun20/dynosim_pd/formal_v2')/(f'C_rep{rep}_{job["job_id"]}' if stage=='C' else f'D_{job["job_id"]}')
  target=ROOT/'qualification'/(f'rep{rep}.json' if stage=='C' else 'holdout.json');target.parent.mkdir(exist_ok=True)
  if not target.exists():
   try:report=audit(root,stage,rep)
   except Exception as e:return {'status':'stopped','reason':'Measurement audit failed','job_id':job['job_id'],'error':repr(e)}
   report['job_id']=job['job_id'];save(target,report)
 cjobs=[j for j in jobs if j['phase']=='C']
 if len(cjobs)<3:
  rep=len(cjobs)
  # Initial cap conservatively covers512-token worst cases; later use observed duration + margin.
  if cjobs:
   last=cjobs[-1];elapsed=int(command(['sacct','-X','-n','-P','-j',last['job_id'],'--format=ElapsedRaw']).split('|')[0]);minutes=max(45,min(150,math.ceil(elapsed/60*1.25+10)))
  else:minutes=150
  args=[sys.executable,str(ROOT/'budget.py'),'submit','--measurement-only','--phase','C','--rep',str(rep),'--gpus','2','--minutes',str(minutes),'--script',str(ROOT/'stage_c.sbatch')]
 elif not any(j['phase']=='D' for j in jobs):args=[sys.executable,str(ROOT/'budget.py'),'submit','--measurement-only','--phase','D','--gpus','2','--minutes','45','--script',str(ROOT/'stage_d.sbatch')]
 else:return {'status':'complete','reason':'Three repetitions and load holdout completed and audited'}
 try:result=command(args)
 except subprocess.CalledProcessError as e:return {'status':'stopped','reason':'Budget/submission gate rejected next job','error':str(e)}
 return {'status':'submitted_next','details':result}
def main():
 p=argparse.ArgumentParser();p.add_argument('--watch',action='store_true');a=p.parse_args();path=ROOT/'measurement_controller_state.json'
 with (ROOT/'measurement_controller.lock').open('a') as lock:
  try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
  except BlockingIOError:raise SystemExit('Measurement controller already running')
  while True:
   try:s=step({})
   except Exception as e:s={'status':'stopped','reason':'Controller exception','error':repr(e)}
   s['updated_unix']=time.time();save(path,s);print(json.dumps(s),flush=True)
   if not a.watch or s['status'] in ['stopped','complete']:break
   time.sleep(60)
if __name__=='__main__':main()
