"""Identity-safe process-tree shutdown; retains actual exit status and library self-kill evidence."""
import argparse,json,os,re,signal,time
from pathlib import Path
import psutil

def identity(proc):
 try:return {'pid':proc.pid,'created':proc.create_time(),'name':proc.name()}
 except psutil.Error:return None

def live(item):
 try:
  p=psutil.Process(item['pid'])
  return abs(p.create_time()-item['created'])<.01 and p.status()!=psutil.STATUS_ZOMBIE
 except psutil.Error:return False

def stop(pid,timeout=30,interval=.1):
 start=time.time_ns();known={};signals=[]
 def discover():
  try:process=psutil.Process(pid);items=[process]+process.children(recursive=True)
  except psutil.Error:items=[]
  for proc in items:
   item=identity(proc)
   if item and proc.pid not in known:known[proc.pid]=item
 discover();root=known.get(pid)
 if root and live(root):
  os.kill(pid,signal.SIGTERM);signals.append({'pid':pid,'signal':'TERM','time_ns':time.time_ns(),'reason':'requested_graceful_shutdown'})
 deadline=time.monotonic()+timeout
 while time.monotonic()<deadline:
  if root and live(root):discover()
  if not any(live(item) for item in known.values()):break
  time.sleep(interval)
 for item in list(known.values()):
  if live(item):
   try:os.kill(item['pid'],signal.SIGKILL);signals.append({'pid':item['pid'],'signal':'KILL','time_ns':time.time_ns(),'reason':'known_process_tree_timeout'})
   except ProcessLookupError:pass
 end=time.monotonic()+3
 while time.monotonic()<end and any(live(item) for item in known.values()):time.sleep(interval)
 return {'root_pid':pid,'start_wall_ns':start,'end_wall_ns':time.time_ns(),'timeout_s':timeout,'process_identities':list(known.values()),'signals_sent_by_project':signals,'surviving_live_pids':[item['pid'] for item in known.values() if live(item)],'note':'Project signals do not capture signals the library sends to itself; shell wait status and service log must also be recorded.'}

def classify(record,code,log):
 text=log.read_text(errors='replace')[-1500000:] if log and log.is_file() else ''
 pid=record['root_pid'];selfkill=f'kill_process_tree called: parent_pid={pid}, include_parent=True, pid={pid}' in text
 drained='Remaining number of requests 0.' in text
 oom=bool(re.search(r'CUDA out of memory|OutOfMemoryError|OOMKilled|oom-kill',text))
 record.update(shell_wait_exit_status=code,library_selfkill_marker=selfkill,drain_zero_observed=drained,oom_marker_observed=oom)
 if code==137 and selfkill and drained and not oom:record['exit_classification']='library_self_sigkill_after_drain; not proof of full resource release'
 elif code==0:record['exit_classification']='normal_exit'
 elif code==143 and any(s['signal']=='TERM' for s in record['signals_sent_by_project']):record['exit_classification']='terminated_by_requested_SIGTERM'
 else:record['exit_classification']='requires_investigation'
 return record
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--pid',type=int);p.add_argument('--output',type=Path,required=True);p.add_argument('--timeout',type=float,default=30);p.add_argument('--finalize',type=int);p.add_argument('--log',type=Path);a=p.parse_args()
 if a.finalize is not None:d=classify(json.loads(a.output.read_text()),a.finalize,a.log)
 else:
  if a.pid is None:p.error('--pid required')
  d=stop(a.pid,a.timeout)
 a.output.write_text(json.dumps(d,indent=2)+'\n')
 if d.get('surviving_live_pids'):raise SystemExit(2)
