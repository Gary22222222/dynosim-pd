"""Fail-closed Slurm budget ledger; only this submit path may launch v2 jobs."""
import argparse,fcntl,hashlib,json,os,re,subprocess,time
from pathlib import Path
ROOT=Path(__file__).resolve().parent
LIVE={'PENDING','RUNNING','CONFIGURING','COMPLETING','SUSPENDED','REQUEUED','RESIZING'}
def usage(ledger):
    totals={p:0. for p in ledger['phase_limits']};actual=0.;rows={}
    ids=','.join(j['job_id'] for j in ledger['jobs'])
    if ids:
        raw=subprocess.check_output(['sacct','-X','-n','-P','-j',ids,'--format=JobIDRaw,State,ElapsedRaw,AllocTRES'],text=True)
        for line in raw.splitlines():
            parts=line.split('|')
            if len(parts)>=4:rows[parts[0]]=parts
    details=[]
    for job in ledger['jobs']:
        if job['job_id'] not in rows:raise RuntimeError('Unknown Slurm accounting state: '+job['job_id'])
        row=rows[job['job_id']];state=row[1].split()[0].rstrip('+');elapsed=int(row[2] or 0)
        gpus=job['gpus']
        for field in row[3].split(','):
            if field.startswith('gres/gpu='):gpus=int(field.split('=')[1])
        used=gpus*elapsed/3600;reserved=max(used,job['gpus']*job['wall_minutes']/60) if state in LIVE else used
        actual+=used;totals[job['phase']]+=reserved
        details.append(dict(job_id=job['job_id'],state=state,actual_gpu_hours=used,charged_or_reserved_gpu_hours=reserved))
    return {'actual_gpu_hours':actual,'reserved_total_gpu_hours':sum(totals.values()),'by_phase':totals,'jobs':details}
def profile_gate():
    frozen=ROOT.parent/'native/frozen.json'
    if not frozen.exists():raise RuntimeError('Native baseline blocked: native profile not reviewed/frozen')
    data=json.loads(frozen.read_text())
    if data.get('scope')!='native_unmodified':raise RuntimeError('Only native unmodified baseline authorized')
    checks={data['profile_path']:data['profile_sha256'],data['io_evidence_path']:data['io_evidence_sha256'],**data['files']}
    for path,digest in checks.items():
        if hashlib.sha256(Path(path).read_bytes()).hexdigest()!=digest:raise RuntimeError('Native profile/evidence hash mismatch: '+path)
def measurement_gate():
    from measurement_protocol import verify
    verify(ROOT/'measurement_protocol.json')

def main():
    ap=argparse.ArgumentParser();ap.add_argument('action',choices=['status','submit']);ap.add_argument('--phase',choices=['A','B','C','D','reserve']);ap.add_argument('--gpus',type=int);ap.add_argument('--minutes',type=int);ap.add_argument('--script',type=Path);ap.add_argument('--rep',type=int,choices=[0,1,2]);ap.add_argument('--measurement-only',action='store_true');ap.add_argument('--dependency');args=ap.parse_args()
    with (ROOT/'budget.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX);path=ROOT/'budget.json';ledger=json.loads(path.read_text());u=usage(ledger)
        if args.action=='submit':
            if args.phase is None or not args.gpus or not args.minutes or not args.script:raise RuntimeError('Missing submission fields')
            if args.gpus<1 or args.minutes<1:raise RuntimeError('Invalid resources')
            script=args.script.resolve();script.relative_to(ROOT)
            cost=args.gpus*args.minutes/60
            if u['reserved_total_gpu_hours']+cost>ledger['limit_gpu_hours']+1e-9:raise RuntimeError('Total GPU budget exceeded')
            if u['by_phase'][args.phase]+cost>ledger['phase_limits'][args.phase]+1e-9:raise RuntimeError('Phase GPU budget exceeded')
            if args.phase in ['C','D']:
                if args.measurement_only:measurement_gate()
                else:profile_gate()
            if args.phase=='C':
                if args.rep is None:raise RuntimeError('C requires explicit --rep')
                if args.rep>0:
                    previous=json.loads((ROOT/'qualification'/f'rep{args.rep-1}.json').read_text())
                    for key in ['complete','protocols_verified','counts_verified','cache_reset_verified','memory_verified','logs_verified']:
                        if previous.get(key) is not True:raise RuntimeError('Previous repeat not qualified: '+key)
            env=dict(os.environ)
            if args.rep is not None:env['FORMAL_REP']=str(args.rep)
            cmd=['sbatch','--parsable',f'--gpus-per-node={args.gpus}',f'--time={args.minutes}']
            if args.dependency:
                if not re.fullmatch(r'afterany:\d+',args.dependency):raise ValueError('Only explicit afterany:jobid dependency accepted')
                cmd+=['--dependency='+args.dependency]
            result=subprocess.check_output(cmd+[str(script)],text=True,env=env).strip()
            jobid=result.split(';')[0]
            if not jobid.isdigit():raise RuntimeError('Unexpected sbatch result: '+result)
            ledger['jobs'].append({'job_id':jobid,'phase':args.phase,'rep':args.rep,'gpus':args.gpus,'wall_minutes':args.minutes,'script':str(script),'script_sha256':hashlib.sha256(script.read_bytes()).hexdigest(),'submitted_unix':time.time(),'purpose':'real_measurement' if args.measurement_only else 'native_or_calibration','dependency':args.dependency})
            path.write_text(json.dumps(ledger,indent=2)+'\n')
            u['reserved_total_gpu_hours']+=cost;u['by_phase'][args.phase]+=cost
            u['jobs'].append({'job_id':jobid,'state':'SUBMITTED','actual_gpu_hours':0.,'charged_or_reserved_gpu_hours':cost})
            print('Submitted',jobid)
        (ROOT/'budget_status.json').write_text(json.dumps(u,indent=2)+'\n');print(json.dumps(u,indent=2))
if __name__=='__main__':main()
